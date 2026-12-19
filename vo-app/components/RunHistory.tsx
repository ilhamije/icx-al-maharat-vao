"use client";

import { useEffect, useState } from "react";
import { Drawer } from "@/components/Drawer";
import { FillNodes } from "@/components/FillNodes";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countsText, reasonText, routineNo, runTone, type Run } from "@/lib/schedules";

// The run history of one routine (GET /schedules/{id}/runs: its last 30 runs, newest first), beside the list: when each run was due, whether it
// ran on schedule or by Run now, how it ended and why a run was skipped. A failure shows its error's name only, never a message.
export function RunHistory({ id, title, onClose }: { id: number; title: string | null; onClose: () => void }) {
  const { t, lang } = useI18n();
  const w = t.reports.runs;
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    apiFetch(`/schedules/${id}/runs`)
      .then(async (r) => {
        if (!r.ok) throw new Error(String(r.status));
        const body = (await r.json()) as Run[] | { items?: Run[] };
        if (live) setRuns(Array.isArray(body) ? body : body.items ?? []); // the contract sends a list; an {items} answer is read the same
      })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [id]);

  const heading = fill(w.title, { no: routineNo(id) });
  return (
    <Drawer title={heading} onClose={onClose}>
      {title && <p className="rp-h-title" dir="auto">{title}</p>}
      <p className="muted small">{w.sub}</p>
      {failed && <p className="error" role="alert">{w.loadFailed}</p>}
      {!runs && !failed && <p className="muted" role="status">{t.shell.loading}</p>}
      {runs && runs.length === 0 && <p className="muted">{w.empty}</p>}
      {runs && runs.length > 0 && (
        <ol className="rp-runs">
          {runs.map((r) => {
            const counts = countsText(r.counts, w.counts, lang);
            return (
              <li key={r.id} className="rp-run">
                <div className="rp-run-top">
                  <span className={`pill ct-tone-${runTone(r.state)}`}>{w.states[r.state] ?? r.state}</span>
                  <span className="pill ct-tone-muted">{w.triggers[r.trigger] ?? r.trigger}</span>
                </div>
                <dl className="rp-run-facts">
                  <div><dt>{w.slot}</dt><dd>{formatDateTime(r.slot_at, lang)}</dd></div>
                  <div><dt>{w.started}</dt><dd>{formatDateTime(r.started_at, lang)}</dd></div>
                  {r.finished_at && <div><dt>{w.finished}</dt><dd>{formatDateTime(r.finished_at, lang)}</dd></div>}
                </dl>
                {r.reason && <p className="rp-run-why">{reasonText(r.reason, w.reasons)}</p>}
                {r.error_class && <p className="rp-run-why error"><FillNodes text={w.error} values={{ name: <bdi dir="ltr">{r.error_class}</bdi> }} /></p>}
                {counts && <p className="muted small">{counts}</p>}
              </li>
            );
          })}
        </ol>
      )}
    </Drawer>
  );
}
