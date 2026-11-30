import type { AgentId } from "./officeSim";

// ONE roster. The backend is the source of truth: vo-api/app/activity_logic.py NODES lists every piece of the system and says which are built, and
// GET /activity sends that to the screens ("built" on each node). The screens therefore never decide for themselves what is built. This file only
// lists the keys the screens know how to draw, in the backend's order, and a test (roster.test.ts) reads the backend file and fails if the two
// ever differ, so a piece added on one side cannot be forgotten on the other.
export const ROSTER = [
  "source", "worker", "mirror", "proof", "analytics", "orchestrator", "analyst", "auditor", "fraud_watch", "compliance", "advisor",
  "bookkeeper", "visualiser", "review", "audit",
] as const;
export type PieceKey = (typeof ROSTER)[number];

type NodeFlags = { key: string; built: boolean };

// Built or planned, as the backend says it. A key the backend does not list is not built.
export const isBuilt = (nodes: readonly NodeFlags[], key: string): boolean => nodes.find((n) => n.key === key)?.built ?? false;

// The four agents of the SAMPLE office are a concept for the demo. Each one stands for the real piece it would become (taken from the plan, v2.1,
// and confirmed by Ilham on 2026-11-30), or for none: a statement run and a payment reminder have no agent of their own in the plan yet.
export const CONCEPTS: Record<AgentId, { counterpart: PieceKey | null }> = {
  slip: { counterpart: "bookkeeper" }, // reads a document and drafts the entry
  recon: { counterpart: "auditor" }, // matches what was paid against what was booked
  stmt: { counterpart: null },
  rem: { counterpart: null },
};

// The sample agents that stand for a real piece (the other direction of the link).
export function conceptsFor(piece: string): AgentId[] {
  return (Object.keys(CONCEPTS) as AgentId[]).filter((id) => CONCEPTS[id].counterpart === piece);
}
