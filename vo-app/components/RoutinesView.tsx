"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { FillNodes, RecordNo } from "@/components/FillNodes";
import { Nums } from "@/components/Nums";
import { RunHistory } from "@/components/RunHistory";
import { ScheduleForm } from "@/components/ScheduleForm";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import type { Board } from "@/lib/missions";
import { usePolling } from "@/lib/polling";
import {
  actionBody, actionFailure, actionPath, buttonsFor, canEdit, INBOX_EVENT, liveCount, modeTarget, nextRunText, ownerOf, reasonText, refusalOf,
  refusalText, routineNo, routineOrder, scheduleLine, stateTone, warnsOfMissions, type Action, type KindInfo, type PersonRef, type Refusal, type Run, type Schedule,
  type ScheduleList,
} from "@/lib/schedules";

const POLL_MS = 60_000;

type Message = { id: number; text: string; bad: boolean };

// Reports > Routines (plans/routines-design.md, 2026-12-18): every routine with when it runs, who gets it, who set it up and who approved it,
// its next and last run, and the buttons the person may press. A button that changes what the office does asks first, in the control tower's
// way (a short question under the routine, Yes or Not now). The run history opens beside the list (?r=<id> in the address).
export function RoutinesView() {
  const { t, lang } = useI18n();
  const w = t.reports.routines;
  const { me } = useAuth();
  const caps = me?.capabilities ?? [];
  const router = useRouter();
  const pathname = usePathname();
  const raw = Number(useSearchParams().get("r"));
  const historyId = Number.isInteger(raw) && raw > 0 ? raw : null;
  const [list, setList] = useState<ScheduleList | null>(null);
  const [kinds, setKinds] = useState<KindInfo[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<Schedule | "new" | null>(null);
  const [asking, setAsking] = useState<{ id: number; action: Action } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);
  const [people, setPeople] = useState<PersonRef[] | null>(null);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const r = await apiFetch("/schedules");
      if (!r.ok) throw new Error(String(r.status));
      setList((await r.json()) as ScheduleList);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);
  usePolling(load, POLL_MS);
  // what each kind is, its default days and time and whether it has a mode: read once; the list still shows without it
  usePolling(async () => {
    if (kinds) return true;
    try {
      const r = await apiFetch("/schedules/kinds");
      if (r.ok) setKinds((await r.json()) as KindInfo[]);
      return r.ok;
    } catch {
      return false;
    }
  }, POLL_MS);

  // The owner of a collections follow-up's missions is stored as an id (params.owner_id); the name comes from the people who may own missions
  // (GET /missions), read once, and only when a routine of a kind with an owner is listed.
  const needsPeople = !!list && !!kinds && list.items.some((s) => s.state !== "cancelled" && kinds.find((k) => k.kind === s.kind)?.params.some((p) => p.type === "user"));
  useEffect(() => {
    if (!needsPeople || people !== null) return;
    let live = true;
    apiFetch("/missions")
      .then(async (r) => { if (live && r.ok) setPeople(((await r.json()) as Board).people); })
      .catch(() => undefined); // without the names the line simply leaves the owner out
    return () => { live = false; };
  }, [needsPeople, people]);

  const openHistory = (id: number | null) => router.push(id === null ? pathname : `${pathname}?r=${id}`, { scroll: false });

  // One button of a routine, after its question was answered Yes. The answer is said under the routine; a refusal because the routine changed
  // meanwhile reads the list again. The shadow/act switch (S5) sends the mode it moves to in the body.
  async function perform(s: Schedule, action: Action) {
    setBusy(true);
    setMessage(null);
    const body = actionBody(s, action);
    const target = modeTarget(s);
    try {
      const r = await apiFetch(actionPath(s.id, action), { method: "POST", body });
      if (!r.ok) {
        let refusal: Refusal = { code: null, values: {}, text: null };
        try {
          refusal = refusalOf(await r.json());
        } catch {
          // no body: the status says enough
        }
        const why = actionFailure(r.status, refusal.code);
        // the page's words for the API's code (approve names who may not receive it), else the words for the status
        setMessage({ id: s.id, text: (refusal.code ? refusalText(refusal, t.reports.codes) : null) ?? w.failures[why], bad: true });
        if (why === "conflict" || why === "notFound") await load();
        return;
      }
      if (action === "run") {
        const run = (await r.json()) as Run;
        setMessage({ id: s.id, text: fill(w.done.run, { state: t.reports.runs.states[run.state] ?? run.state }), bad: run.state === "failed" });
        window.dispatchEvent(new Event(INBOX_EVENT)); // a report may have landed in my own inbox
      } else if (action === "mode") {
        setMessage({ id: s.id, text: fill(w.done.mode, { mode: w.modeName[target] }), bad: false });
      } else {
        setMessage({ id: s.id, text: w.done[action], bad: false });
      }
      setAsking(null);
      await load();
    } catch {
      setMessage({ id: s.id, text: w.failures.failed, bad: true });
    } finally {
      setBusy(false);
    }
  }

  if (!list) return failed ? <p className="error" role="alert">{w.loadFailed}</p> : <p className="muted" role="status">{t.shell.loading}</p>;

  const items = routineOrder(list.items);
  const inUse = liveCount(items);
  const full = inUse >= list.limit;
  const canManage = caps.includes("manage_routines");
  const kindName = (k: string) => (t.reports.kinds as Record<string, { name: string } | undefined>)[k]?.name ?? k;
  const hasMode = (k: string) => !!kinds?.find((x) => x.kind === k)?.has_mode;
  const lineWords = { days: t.reports.days.short, everyDay: t.reports.days.everyDay, noDays: t.reports.days.none, to: w.to, more: w.more, nobody: w.nobody };
  const historyOf = historyId === null ? null : items.find((s) => s.id === historyId) ?? null;

  return (
    <section className="card ib-card" aria-labelledby="rp-routines">
      <div className="rp-head">
        <h2 id="rp-routines">{w.title}</h2>
        {canManage && (
          <button type="button" className="btn" disabled={full || !kinds} title={full ? fill(w.atLimit, { limit: list.limit }) : undefined} onClick={() => setEditing("new")}>
            {w.newButton}
          </button>
        )}
      </div>
      <p className="ib-sub rp-note">{w.note}</p>
      {failed && <p className="error" role="alert">{w.loadFailed}</p>}
      {full && <p className="muted small" role="status">{fill(w.atLimit, { limit: list.limit })}</p>}

      {items.length === 0 ? (
        <p className="muted">{w.empty}</p>
      ) : (
        <ul className="rp-routines">
          {items.map((s) => {
            const no = routineNo(s.id);
            // the shadow/act switch (S5) is among them for management, on a kind that has a mode
            const actions = buttonsFor(s, caps, kinds ?? []);
            const target = modeTarget(s);
            const owner = s.state === "cancelled" ? null : ownerOf(s, kinds ?? [], people);
            const left = s.state === "cancelled" ? [] : s.recipients.filter((x) => !x.ok);
            const approval = s.approved_by ? fill(w.approvedBy, { name: s.approved_by.name, time: formatDateTime(s.approved_at, lang) }) : s.state === "draft" ? w.waits : null;
            const last = s.last_run;
            const next = nextRunText(s, lang);
            return (
              <li key={s.id} className="rp-routine" data-state={s.state}>
                <div className="rp-r-top">
                  <RecordNo text={no} />
                  <strong dir="auto">{s.title}</strong>
                  <span className={`pill ct-tone-${stateTone(s.state)}`}>{w.states[s.state]}</span>
                  {hasMode(s.kind) && <span className={`pill ${s.mode === "act" ? "ct-tone-ok" : "ct-tone-muted"}`}>{w.modes[s.mode]}</span>}
                </div>
                <p className="rp-r-line">
                  <Nums text={`${kindName(s.kind)} · ${scheduleLine(s, lang, lineWords)}`} />
                  {owner?.ok && <> · <FillNodes text={w.owner} values={{ name: <bdi>{owner.name}</bdi> }} /></>}
                </p>
                <p className="rp-r-who">{[fill(w.setUpBy, { name: s.created_by.name }), approval].filter(Boolean).join(" · ")}</p>
                {left.map((x) => <p key={x.id} className="rp-r-warn">{fill(w.notOk, { name: x.name })}</p>)}
                {owner && !owner.ok && <p className="rp-r-warn">{w.ownerGone}</p>}
                <p className="rp-r-runs">
                  {next && <span>{fill(w.next, { time: next })}</span>}
                  <span>
                    {last
                      ? fill(w.last, { state: t.reports.runs.states[last.state] ?? last.state, time: formatRelative(last.started_at, lang) })
                        + (last.reason ? ` (${reasonText(last.reason, t.reports.runs.reasons)})` : "")
                      : w.noRun}
                  </span>
                </p>
                {asking?.id === s.id ? (
                  <div className="card ct-confirm rp-confirm" role="alertdialog" aria-label={w.actions[asking.action]}>
                    <p>
                      <FillNodes text={w.confirm[asking.action]} values={{ no: <RecordNo text={no} />, mode: w.modeName[target] }} />
                      {asking.action === "mode" && <> {w.modeEffect[target]}</>}
                      {warnsOfMissions(s, asking.action, kinds ?? []) && <> {w.actWarning}</>}
                    </p>
                    <div className="row">
                      <button type="button" className={asking.action === "cancel" || asking.action === "pause" ? "btn btn-danger" : "btn"} disabled={busy} onClick={() => void perform(s, asking.action)}>
                        {w.confirm.yes}
                      </button>
                      <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => setAsking(null)}>{w.confirm.no}</button>
                    </div>
                  </div>
                ) : (
                  <div className="rp-r-actions">
                    {canEdit(s, caps) && <button type="button" className="btn btn-quiet" disabled={!kinds} onClick={() => setEditing(s)}>{w.edit}</button>}
                    {actions.map((a) => (
                      <button key={a} type="button" className={a === "cancel" ? "btn btn-quiet rp-cancel" : "btn btn-quiet"} disabled={busy} onClick={() => { setMessage(null); setAsking({ id: s.id, action: a }); }}>
                        {a === "mode" ? w.modeButton[target] : w.actions[a]}
                      </button>
                    ))}
                    <button type="button" className="btn btn-quiet" onClick={() => openHistory(s.id)}>{w.history}</button>
                  </div>
                )}
                {message?.id === s.id && <p className={message.bad ? "error" : "muted"} role={message.bad ? "alert" : "status"}>{message.text}</p>}
              </li>
            );
          })}
        </ul>
      )}
      <p className="ib-note">{fill(w.inUse, { n: inUse, limit: list.limit })}</p>

      {editing && kinds && (
        <ScheduleForm
          schedule={editing === "new" ? undefined : editing}
          kinds={kinds}
          onClose={() => setEditing(null)}
          onSaved={(s) => {
            setEditing(null);
            setAsking(null);
            // changing a routine that runs sends it back for approval; a save that changed nothing leaves it as it was
            setMessage({ id: s.id, text: s.state === "draft" ? t.reports.form.draftNote : t.reports.form.saved, bad: false });
            void load();
          }}
        />
      )}
      {historyId !== null && <RunHistory key={historyId} id={historyId} title={historyOf?.title ?? null} onClose={() => openHistory(null)} />}
    </section>
  );
}
