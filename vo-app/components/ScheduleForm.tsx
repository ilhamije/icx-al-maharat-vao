"use client";

import { useEffect, useRef, useState } from "react";
import { FillNodes, RecordNo } from "@/components/FillNodes";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { localeFor, TIME_ZONE, zoneLabel } from "@/lib/format";
import type { Messages } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/provider";
import type { Board } from "@/lib/missions";
import {
  editResetsApproval, formProblem, numberFromInput, ownerChoices, paramDefaults, paramProblem, recipientChoices, refusalOf, refusalText, routineNo,
  scheduleBody, TITLE_MAX, WEEK, type KindInfo, type KindParam, type ParamProblem, type PersonRef, type Refusal, type Schedule, type ScheduleValues,
} from "@/lib/schedules";

// The settings a kind brings to the form besides its days, time and recipients, drawn by kind. The briefing has none. The collections
// follow-up (S5) has its thresholds, each with its default and the source of that default next to it, and the person who owns its missions.
export type KindFieldsProps = {
  info: KindInfo;
  params: Record<string, unknown>;
  setParams: (next: Record<string, unknown>) => void;
  people: PersonRef[] | null; // the active people who may own missions (GET /missions); null while they are read
};
export const KIND_FIELDS: Partial<Record<string, (p: KindFieldsProps) => React.ReactNode>> = {
  collections_followup: (p) => <ParamFields {...p} />,
};

// A kind's settings as GET /schedules/kinds lists them, in its order. The defaults and their sources are the API's (vo-api
// app/routines/registry.py: 30 days from ops/OPS_commands.md line 12, CMD-04; 200 SAR, Dr. Mohamed 2026-10-14; the 200 SAR unmatched-payment
// hold, Ilham 2026-10-17; 10 missions and due in 2 days, office defaults): the form shows them and never keeps its own copy, so a changed
// default cannot drift from what the routine really uses. A number is typed within the kind's bounds; a person is chosen from those who may
// own missions.
function ParamFields({ info, params, setParams, people }: KindFieldsProps) {
  const { t, lang } = useI18n();
  const f = t.reports.form;
  const words = t.reports.params as Record<string, { label: string; hint: string } | undefined>;
  const unit = (u: string | null) => (u ? (t.reports.units as Record<string, string>)[u] ?? u : "");
  const set = (key: string, v: unknown) => setParams({ ...params, [key]: v });
  const number = (v: unknown) => (typeof v === "number" ? new Intl.NumberFormat(localeFor(lang)).format(v) : String(v));
  // "Default 30 days · Source: ops/OPS_commands.md CMD-04": the source is the API's own words (English), kept in its own direction
  const about = (p: KindParam) => (
    <small className="muted rp-hint rp-src">
      {words[p.key]?.hint && <>{words[p.key]!.hint} </>}
      {p.default !== null && p.default !== undefined && p.type !== "user" && (
        <>{fill(f.paramDefault, { value: `${number(p.default)} ${unit(p.unit)}`.trim() })} · </>
      )}
      <FillNodes text={f.paramSource} values={{ source: <bdi dir="auto">{p.source}</bdi> }} />
    </small>
  );

  return (
    <fieldset className="rp-fieldset">
      <legend>{f.settings}</legend>
      <p className="muted small">{f.settingsHint}</p>
      {info.params.map((p) => {
        const label = words[p.key]?.label ?? p.key;
        const v = params[p.key];
        if (p.type === "user") {
          const current = typeof v === "string" && v ? v : "";
          return (
            <label key={p.key} className="field rp-param">
              <span>{label}</span>
              {people === null ? (
                <small className="muted" role="status">{t.shell.loading}</small>
              ) : (
                <select required={p.required} value={current} onChange={(e) => set(p.key, e.target.value || null)}>
                  <option value="" disabled={p.required}>{f.pick}</option>
                  {ownerChoices(people, current).map((c) => <option key={c.id} value={c.id}>{c.ok ? c.name : f.ownerGone}</option>)}
                </select>
              )}
              {about(p)}
            </label>
          );
        }
        return (
          <label key={p.key} className="field rp-param">
            <span>{label}</span>
            <span className="rp-param-row">
              <input
                type="number"
                inputMode="decimal"
                dir="ltr"
                required={p.required}
                min={p.min ?? undefined}
                max={p.max ?? undefined}
                step="any"
                value={typeof v === "number" && Number.isFinite(v) ? v : ""}
                onChange={(e) => set(p.key, numberFromInput(e.target.value))}
              />
              {p.unit && <span className="muted small">{unit(p.unit)}</span>}
            </span>
            {about(p)}
          </label>
        );
      })}
    </fieldset>
  );
}

// The words for a setting that keeps the form from being sent ("“Overdue for more than” must be at least 1.").
function paramProblemText(pp: ParamProblem, t: Messages): string {
  const name = (t.reports.params as Record<string, { label: string } | undefined>)[pp.key]?.label ?? pp.key;
  const w = t.reports.form.paramProblems;
  const why = pp.why === "missing" && pp.param.type === "user" ? "person" : pp.why;
  return fill(w[why], { name, min: pp.param.min ?? "", max: pp.param.max ?? "" });
}

type Props = {
  schedule?: Schedule; // given: change it; left out: a new one
  kinds: KindInfo[];
  onClose: () => void;
  onSaved: (s: Schedule) => void;
};

// The one form for a routine, new or changed (the mission form's dialog). It is always saved as a draft: a routine runs only after a manager
// approved it, and changing one that runs sends it back for approval (the API clears the approval; the form says so before saving).
export function ScheduleForm({ schedule, kinds, onClose, onSaved }: Props) {
  const { t, lang } = useI18n();
  const f = t.reports.form;
  const ref = useRef<HTMLDialogElement>(null);
  const first = schedule ? kinds.find((k) => k.kind === schedule.kind) : kinds[0];
  const [kind, setKind] = useState(schedule?.kind ?? first?.kind ?? "");
  const [title, setTitle] = useState(schedule?.title ?? "");
  const [weekdays, setWeekdays] = useState<number[]>(schedule?.weekdays ?? first?.default_weekdays ?? []);
  const [at, setAt] = useState(schedule?.at_local ?? first?.default_at ?? "");
  const [params, setParams] = useState<Record<string, unknown>>(schedule?.params ?? paramDefaults(first));
  const [recipients, setRecipients] = useState<string[]>(schedule?.recipients.map((r) => r.id) ?? []);
  const [people, setPeople] = useState<PersonRef[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => { ref.current?.showModal(); }, []);
  // Who can be picked. The contract names no list of the people who may receive a kind's report, so the form offers the active people who may
  // own missions (GET /missions; every one of them may see the figures today), plus anyone already on the routine; the API checks each one
  // again and names who does not qualify (Build notes in plans/routines-design.md, 2026-12-18).
  useEffect(() => {
    let live = true;
    apiFetch("/missions")
      .then(async (r) => { if (live) setPeople(r.ok ? ((await r.json()) as Board).people : []); })
      .catch(() => { if (live) setPeople([]); });
    return () => { live = false; };
  }, []);

  const info = kinds.find((k) => k.kind === kind);
  const kindWords = (k: string) => (t.reports.kinds as Record<string, { name: string; text: string } | undefined>)[k];
  const values: ScheduleValues = { kind, title, params, weekdays, at_local: at, recipients };
  const problem = formProblem(values, info);
  const settingProblem = problem === "params" ? paramProblem(info, params) : null;
  const choices = recipientChoices(people ?? [], schedule?.recipients ?? []);
  const zone = zoneLabel(new Date(), schedule?.tz ?? TIME_ZONE, lang);

  function pickKind(k: string) {
    const next = kinds.find((x) => x.kind === k);
    setKind(k);
    setWeekdays(next?.default_weekdays ?? []);
    setAt(next?.default_at ?? "");
    setParams(paramDefaults(next));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (problem) return;
    setBusy(true);
    setFailed(null);
    try {
      const body = JSON.stringify(scheduleBody(values));
      const r = schedule
        ? await apiFetch(`/schedules/${schedule.id}`, { method: "PATCH", body })
        : await apiFetch("/schedules", { method: "POST", body });
      if (r.ok) {
        onSaved((await r.json()) as Schedule);
        return;
      }
      let refusal: Refusal = { code: null, values: {}, text: null };
      try {
        refusal = refusalOf(await r.json());
      } catch {
        // no body: the status says enough
      }
      // 422: a value, a recipient or an owner the API refused (its code names who); 409: too many routines (new) or cancelled meanwhile (change).
      // A 422 without a code (a field FastAPI refused) keeps the API's own words, so nothing is hidden.
      const byStatus = r.status === 422 || r.status === 400 ? f.bad : r.status === 409 ? (schedule ? f.cancelled : f.limit) : r.status === 403 ? f.forbidden : f.failed;
      setFailed(refusalText(refusal, t.reports.codes) ?? byStatus);
    } catch {
      setFailed(f.failed);
    }
    setBusy(false);
  }

  const toggleDay = (d: number) => setWeekdays((w) => (w.includes(d) ? w.filter((x) => x !== d) : [...w, d]));
  const togglePerson = (id: string) => setRecipients((rs) => (rs.includes(id) ? rs.filter((x) => x !== id) : [...rs, id]));
  const Extra = info ? KIND_FIELDS[info.kind] : undefined;

  return (
    <dialog ref={ref} className="dialog ms-dialog" onClose={onClose} onKeyDown={(e) => e.stopPropagation()} aria-labelledby="routine-form-title">
      <form onSubmit={submit}>
        <h2 id="routine-form-title">
          {schedule ? <FillNodes text={f.editTitle} values={{ no: <RecordNo text={routineNo(schedule.id)} /> }} /> : f.newTitle}
        </h2>
        <p className={schedule && editResetsApproval(schedule) ? "rp-warn small" : "muted small"}>{schedule && editResetsApproval(schedule) ? f.resetNote : f.draftNote}</p>
        <label className="field">
          <span>{f.kind}</span>
          <select required value={kind} disabled={!!schedule} onChange={(e) => pickKind(e.target.value)}>
            <option value="" disabled>{f.pick}</option>
            {kinds.map((k) => <option key={k.kind} value={k.kind}>{kindWords(k.kind)?.name ?? k.kind}</option>)}
          </select>
        </label>
        {kindWords(kind) && <p className="muted small rp-kind-text">{kindWords(kind)!.text}</p>}
        <label className="field">
          <span>{f.title}</span>
          <input maxLength={TITLE_MAX} value={title} dir="auto" placeholder={kindWords(kind)?.name ?? f.titleHint} onChange={(e) => setTitle(e.target.value)} />
          <small className="muted rp-hint">{f.titleHint}</small>
        </label>
        <fieldset className="rp-fieldset">
          <legend>{f.days}</legend>
          <div className="chips">
            {WEEK.map((d) => (
              <button key={d} type="button" className="chip" aria-pressed={weekdays.includes(d)} onClick={() => toggleDay(d)}>{t.reports.days.long[d]}</button>
            ))}
          </div>
        </fieldset>
        <label className="field">
          <span>{f.time}</span>
          <input type="time" required step={60} value={at} dir="ltr" onChange={(e) => setAt(e.target.value)} />
          <small className="muted rp-hint">{fill(f.zone, { zone })}</small>
        </label>
        {Extra && info && Extra({ info, params, setParams, people })}
        <fieldset className="rp-fieldset">
          <legend>{f.recipients}</legend>
          <p className="muted small">{f.recipientsHint}</p>
          {people === null ? (
            <p className="muted small" role="status">{t.shell.loading}</p>
          ) : choices.length === 0 ? (
            <p className="muted small">{f.noPeople}</p>
          ) : (
            <ul className="rp-people">
              {choices.map((p) => (
                <li key={p.id}>
                  <label className="rp-person">
                    <input type="checkbox" checked={recipients.includes(p.id)} onChange={() => togglePerson(p.id)} />
                    <span dir="auto">{p.name}</span>
                    {!p.ok && <small className="rp-warn">{f.notAllowed}</small>}
                  </label>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        {problem && <p className="muted small" role="status">{settingProblem ? paramProblemText(settingProblem, t) : f.problems[problem]}</p>}
        {failed && <p className="error" role="alert" dir="auto">{failed}</p>}
        <div className="dialog-actions">
          <button type="submit" className="btn" disabled={busy || problem !== null}>{busy ? f.saving : schedule ? f.save : f.create}</button>
          <button type="button" className="btn btn-quiet" onClick={() => ref.current?.close()}>{f.cancel}</button>
        </div>
      </form>
    </dialog>
  );
}
