"use client";

import { Nums } from "@/components/Nums";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import type { Sim } from "@/lib/officeSim";
import { queueNote, queueTitle } from "@/lib/officeSimText";

// The queue of the SAMPLE office. Deciding here only changes the sample (ledger rows, wall lines); nothing real is touched.
export function SampleQueue({ sim, tick, onChange }: { sim: Sim; tick: number; onChange: () => void }) {
  const { t } = useI18n();
  const { me } = useAuth();
  const s = t.office.sim;
  void tick;
  const name = me?.full_name?.split(" ")[0] ?? s.you;
  return (
    <section className="card" aria-label={s.queueTitle}>
      <h2>{s.queueTitle} <span className="muted small"><Nums text={fill(s.open, { n: sim.queue.length })} /></span></h2>
      <p className="muted small" style={{ marginBlockStart: 0 }}>{s.sampleHint}</p>
      {sim.queue.length === 0 && <p className="muted">{s.queueNone}</p>}
      <div className="sample-queue">
        {sim.queue.map((q) => (
          <article key={q.id} className={`qcard sample ${q.type}`}>
            <header>
              <span><b>{s.kinds[q.kind]}</b> <span className="sample-tag">{t.office.sampleTag}</span></span>
              <time className="num">{q.time}</time>
            </header>
            <div className="qthumb" aria-hidden="true">{q.kind === "payment" || q.kind === "exception" ? s.thumbSlip : s.thumbPdf}</div>
            <div className="qbody">
              <strong dir="auto"><Nums text={queueTitle(s, q)} /></strong>
              <p dir="auto"><Nums text={queueNote(s, q)} /></p>
              <p className="muted" dir="auto">{fill(s.from, { name: s.agents[q.from] })}</p>
            </div>
            <div className="qacts">
              <button type="button" className="btn" title={s.sampleHint} onClick={() => { sim.resolve(q.id, "ok", name); onChange(); }}>{q.type === "exc" ? s.resolve : s.approve}</button>
              <button type="button" className="btn btn-quiet" title={s.sampleHint} onClick={() => { sim.resolve(q.id, "no", name); onChange(); }}>{q.type === "exc" ? s.dismiss : s.reject}</button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
