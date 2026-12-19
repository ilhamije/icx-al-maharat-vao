// ONE roster. The backend is the source of truth: vo-api/app/activity_logic.py NODES lists every piece of the system and says which are built, and
// GET /activity sends that to the screens ("built" on each node). The screens therefore never decide for themselves what is built. This file only
// lists the keys the screens know how to draw, in the backend's order, and a test (roster.test.ts) reads the backend file and fails if the two
// ever differ, so a piece added on one side cannot be forgotten on the other.
export const ROSTER = [
  "source", "worker", "mirror", "proof", "analytics", "orchestrator", "analyst", "auditor", "fraud_watch", "compliance", "advisor",
  "bookkeeper", "visualiser", "review", "audit", "scheduler", // scheduler: the routines' runner (plans/routines-design.md, 2026-12-18)
] as const;
export type PieceKey = (typeof ROSTER)[number];

type NodeFlags = { key: string; built: boolean };

// Built or planned, as the backend says it. A key the backend does not list is not built.
export const isBuilt = (nodes: readonly NodeFlags[], key: string): boolean => nodes.find((n) => n.key === key)?.built ?? false;
