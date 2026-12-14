import Link from "next/link";

export type StatTone = "brand" | "danger" | "warn" | "ok";

// One number with a name, a small tinted icon and a hint (the Orbit dashboard's stat card, in this app's colours). Only real figures go in: there is
// no "change since last month" because the app keeps no history of these counts. The whole card is a link to where the number is handled.
export function StatCard({ label, value, hint, icon, tone, href }: {
  label: string;
  value: string | number;
  hint?: string;
  icon: string[];
  tone: StatTone;
  href?: string;
}) {
  const body = (
    <>
      <span className="stat-head">
        <span className="stat-label">{label}</span>
        <span className={`stat-icon tone-${tone}`} aria-hidden="true">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
            {icon.map((d, i) => <path key={i} d={d} />)}
          </svg>
        </span>
      </span>
      {/* a figure is set big and left to right; a word (such as "Matches the source") reads at title size in the page's own direction */}
      <strong className={typeof value === "number" || /^[\d.,\s…%+-]+$/.test(String(value)) ? "stat-value num" : "stat-value stat-value-text"}>{value}</strong>
      {hint && <span className="stat-hint">{hint}</span>}
    </>
  );
  return href ? <Link href={href} className="card stat-card">{body}</Link> : <div className="card stat-card">{body}</div>;
}
