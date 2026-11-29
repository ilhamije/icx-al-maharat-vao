"use client";

import { columnsOf, periodOf, sourceText, type Evidence } from "@/lib/chat";
import { formatAmount, formatDate } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

// The figures behind an answer or a card: the rows and the exact query. Shared by Ask the Accountant and the finance summary,
// because both use the same metrics and must show the same evidence.
export function EvidenceTable({ e }: { e: Evidence }) {
  const { t, lang } = useI18n();
  const cols = columnsOf(e.rows);
  const p = periodOf(e.params);
  const day = (d: string | null) => (d ? formatDate(`${d}T12:00:00Z`, lang) : "…");
  const words = (t.ask.metrics as Record<string, { title: string; note: string }>)[e.metric]; // the API names are English: translate by metric id
  // "by month", "by customer" (sales, receivables), "by supplier" (purchases, payables)
  const by = e.params.group_by === "partner" ? (e.metric === "purchases" || e.metric === "payables" ? "supplier" : "customer") : e.params.group_by;
  const grouped = typeof by === "string" ? (t.ask.groupBy as Record<string, string>)[by] : undefined;
  const label = (c: string) => (t.ask.columns as Record<string, string>)[c] ?? c;
  return (
    <details className="card" style={{ marginBlockStart: ".5rem" }}>
      <summary dir="auto">
        {words?.title ?? e.title}
        {grouped && <span className="muted"> · {grouped}</span>}
        {p && <span className="muted"> · <span dir="ltr">{day(p.from)} – {day(p.to)}</span></span>}
      </summary>
      <p className="muted" dir="auto">{words?.note ?? e.note}</p>
      {e.rows.length === 0 ? (
        <p className="muted">{t.ask.empty}</p>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>{cols.map((c) => <th key={c} scope="col">{label(c)}</th>)}</tr>
            </thead>
            <tbody>
              {e.rows.map((r, i) => (
                <tr key={i}>
                  {cols.map((c) => (
                    <td key={c} dir={typeof r[c] === "number" ? "ltr" : "auto"} style={typeof r[c] === "number" ? { textAlign: "end" } : undefined}>
                      {typeof r[c] === "number" ? (c === "documents" || c === "lines" ? r[c] : formatAmount(r[c] as number, lang)) : r[c]}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {e.truncated && <p className="muted">{t.ask.truncated}</p>}
      <p className="muted" style={{ marginBlockEnd: ".2rem" }}>{t.ask.source}</p>
      <pre dir="ltr" style={{ margin: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontSize: ".85rem" }}>{sourceText(e.source)}</pre>
    </details>
  );
}
