export type AuditEvent = {
  id: number;
  at: string;
  event: string;
  email: string | null;
  ip: string | null;
  detail: Record<string, unknown> | null;
};
export type AuditLog = { items: AuditEvent[]; total: number; events: string[] };
export type AuditCount = { key: string; count: number };
export type AuditSummary = { days: number; total: number; by_event: AuditCount[]; by_day: AuditCount[] };

// "rule: dup_payment, enabled: false". Objects are shown as JSON so nothing is hidden.
export function detailText(detail: AuditEvent["detail"]): string {
  if (!detail) return "";
  return Object.entries(detail)
    .map(([k, v]) => `${k}: ${typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)}`)
    .join(", ");
}

// Bar width in percent, at least 2 so a small non-zero count stays visible; 0 stays 0.
export function barPercent(count: number, max: number): number {
  if (count <= 0 || max <= 0) return 0;
  return Math.max(2, Math.round((count / max) * 100));
}

// Event names the app can describe. Unknown names are shown as they are.
export function eventLabel(labels: Record<string, string>, event: string): string {
  return labels[event] ?? event;
}
