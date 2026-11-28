import type { Freshness } from "./sync";

// Words for the "last data sync" tile, by what the API says about the copy of the books.
export type SyncTile = "none" | "unproven" | "ok" | "stale";

export function syncTile(f: Freshness | null): SyncTile | null {
  if (!f) return null;
  if (f.state === "no_data") return "none";
  return f.state;
}

// The three severities as links to the full list, filtered. Only the ones with something open are alarming.
export function severityLink(severity: "high" | "medium" | "low"): string {
  return `/alerts?severity=${severity}`;
}
