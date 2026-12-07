"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityView } from "@/components/ActivityView";
import { Nums } from "@/components/Nums";
import { ChatDockSlot } from "@/lib/chatDock";
import { OfficeFloor } from "@/components/OfficeFloor";
import { AutomationStrip } from "@/components/AutomationStrip";
import { SkinPicker } from "@/components/SkinPicker";
import { useChosenSkin } from "@/lib/useChosenSkin";
import { OfficeQueue } from "@/components/OfficeQueue";
import { OfficeScene } from "@/components/OfficeScene";
import { SampleQueue } from "@/components/SampleQueue";
import { formatClock, newEvents, routeFor, toneOf, type Activity, type Fx } from "@/lib/activity";
import { usePolling } from "@/lib/polling";
import { jobCounts, type Jobs } from "@/lib/jobs";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { MIN_FLOOR_WIDTH, defaultModeFor, effectiveMode, mergeFeed, modeKey, parseMode, type OfficeMode } from "@/lib/office";
import { Sim } from "@/lib/officeSim";

const POLL_MS = 5000;
const FX_MS = 2600;
const FEED_MAX = 40;

// True while the window is at least `px` wide. The floor is a drawing that must stay readable, so below 1230 px the List takes its place.
function useWide(px: number): boolean {
  const query = `(min-width: ${px}px)`;
  const [wide, setWide] = useState(() => (typeof window === "undefined" ? true : window.matchMedia(query).matches));
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setWide(m.matches);
    on();
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, [query]);
  return wide;
}

export function OfficeView() {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const o = t.office;
  const wide = useWide(MIN_FLOOR_WIDTH);
  const [chosen, setChosen] = useState<OfficeMode | null>(null); // what this person picked, if they ever did
  const [data, setData] = useState<Activity | null>(null);
  const [failed, setFailed] = useState(false);
  const [fx, setFx] = useState<Fx[]>([]);
  const [sample, setSample] = useState(false);
  const skin = useChosenSkin(); // the Dashboard wears the chosen mode; nothing else in the app does
  const [jobs, setJobs] = useState<Jobs | null>(null);
  const [paused, setPaused] = useState(false);
  const [tick, setTick] = useState(0);
  const [full, setFull] = useState(false);
  const simRef = useRef<Sim | null>(null);
  const seen = useRef<Set<string>>(new Set());
  const first = useRef(true);
  const reduced = useRef(false);
  const demoSeen = useRef(false);

  const caps = me?.capabilities ?? [];
  const mode = effectiveMode(chosen ?? defaultModeFor(caps), wide);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const r = await apiFetch("/activity");
      if (!r.ok) throw new Error(String(r.status));
      const d = (await r.json()) as Activity;
      setData(d);
      setFailed(false);
      if (d.demo && !demoSeen.current) {
        demoSeen.current = true;
        setSample(true); // a demo instance opens on the sample office, marked as such; the viewer can switch to the real pieces
      }
      const fresh = newEvents(seen.current, d.events, first.current);
      first.current = false;
      if (fresh.length && !reduced.current) {
        const added = fresh.map((e, i) => ({ id: `${e.id}#${Date.now()}${i}`, route: routeFor(e), tone: toneOf(e.result) }));
        setFx((cur) => [...cur, ...added]);
        setTimeout(() => setFx((cur) => cur.filter((f) => !added.some((x) => x.id === f.id))), FX_MS + 800);
      }
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);

  useEffect(() => {
    reduced.current = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    if (reduced.current) setPaused(true); // nothing moves until the viewer asks
  }, []);

  usePolling(load, POLL_MS);

  // The job queue. A role that may not read it (403) simply has no job line; that is not a failure to retry.
  usePolling(async () => {
    try {
      const r = await apiFetch("/jobs");
      if (r.status === 403) { setJobs(null); return true; }
      if (!r.ok) throw new Error(String(r.status));
      setJobs((await r.json()) as Jobs);
      return true;
    } catch {
      return false;
    }
  }, POLL_MS);

  useEffect(() => {
    if (!me) return;
    try {
      setChosen(parseMode(localStorage.getItem(modeKey(me.id))));
    } catch {
      // the choice is a convenience; the default for the role applies
    }
  }, [me]);

  const demo = !!data?.demo;
  const sampling = demo && sample && mode === "floor";
  if (sampling && !simRef.current) simRef.current = new Sim();

  useEffect(() => {
    if (!sampling || paused) return;
    let last = performance.now();
    let frame = 0;
    const loop = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      simRef.current?.step(dt);
      setTick((n) => n + 1);
      frame = requestAnimationFrame(loop);
    };
    frame = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(frame);
  }, [sampling, paused]);

  useEffect(() => {
    if (!full) return;
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFull(false);
    };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [full]);

  function choose(next: OfficeMode) {
    setChosen(next);
    if (!me) return;
    try {
      localStorage.setItem(modeKey(me.id), next);
    } catch {
      // not saved: the page still works
    }
  }

  if (failed && !data) return <p role="alert">{o.failedLoad}</p>;
  if (!data) return <p className="muted">{t.shell.loading}</p>;
  const feed = mergeFeed(data.events, [], FEED_MAX);
  const sim = simRef.current;

  return (
    <div className={full ? "office office-full" : "office"} data-mode={mode} data-office-skin={skin}>
      <p className="sr-only">{o.intro}</p>

      <div className="office-bar">
        <div className="office-seg" role="group" aria-label={o.view}>
          <button type="button" aria-pressed={mode === "floor"} disabled={!wide} title={wide ? undefined : o.floorNeedsWidth} onClick={() => choose("floor")}>{o.floor}</button>
          <button type="button" aria-pressed={mode === "list"} onClick={() => choose("list")}>{o.list}</button>
        </div>
        {mode === "floor" && demo && (
          <button type="button" className="btn btn-quiet" aria-pressed={sample} onClick={() => setSample((v) => !v)}>
            {sample ? o.sampleOff : o.sampleOn}
          </button>
        )}
        {sampling && (
          <button type="button" className="btn btn-quiet" aria-pressed={paused} onClick={() => setPaused((v) => !v)}>
            {paused ? o.sim.resume : o.sim.pause}
          </button>
        )}
        <span className="office-tools">
          <SkinPicker />
          {wide && (
            <button type="button" className="btn btn-quiet" aria-pressed={full} onClick={() => setFull((v) => !v)}>
              {full ? o.exitFull : o.fullScreen}
            </button>
          )}
        </span>
        <span className="muted small office-updated"><Nums text={fill(o.updated, { time: formatClock(data.generated_at, lang) })} /></span>
      </div>

      <div className="office-view">
        {caps.includes("view_automation") && <AutomationStrip data={data} jobs={jobs} />}
        {mode === "floor" ? (
          <section className="card office-floor" aria-label={t.nav.office}>
            {sampling && sim ? (
              <>
                <p className="sample-line" role="status" title={o.sampleNote}>
                  <strong>{o.sampleBadge}.</strong> {o.sampleLine}{" "}
                  <button type="button" className="linkbtn" onClick={() => setSample(false)}>{o.sampleOff}</button>
                </p>
                <OfficeScene sim={sim} tick={tick} nodes={data.nodes} />
              </>
            ) : (
              <>
                {jobs && (
                  <p className="muted small jobs-line" role="status">
                    <Nums text={fill(o.jobsLine, { ...jobCounts(jobs), hours: jobs.window_hours })} />
                  </p>
                )}
                <OfficeFloor data={data} feed={feed} fx={fx} jobs={jobs} />
              </>
            )}
          </section>
        ) : (
          <ActivityView embedded />
        )}
      </div>

      <div className="office-side">
        {sampling && sim && <SampleQueue sim={sim} tick={tick} onChange={() => setTick((n) => n + 1)} />}
        <OfficeQueue attention={data.attention} />
      </div>

      <ChatDockSlot className="office-chat" />
    </div>
  );
}
