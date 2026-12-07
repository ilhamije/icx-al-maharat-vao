// The job queue as GET /jobs returns it (see vo-api app/schemas.py JobsOut). Technical words and counts only, never record content.
export type Job = {
  id: string;
  process: string;
  agent: string; // a node key of the roster
  tool: string | null;
  state: "queued" | "running" | "done" | "failed";
  step: string | null;
  done: number;
  total: number | null;
  percent: number | null; // only a running job that knows its total has one
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
};

export type Jobs = { queued: Job[]; running: Job[]; failed: Job[]; done: Job[]; window_hours: number };

// The oldest running job of each piece (the list arrives oldest first).
export function runningByAgent(jobs: Jobs | null): Record<string, Job> {
  const out: Record<string, Job> = {};
  for (const j of jobs?.running ?? []) if (!(j.agent in out)) out[j.agent] = j;
  return out;
}

// What to print beside the state of a piece: the percent when the job knows its total, else the step name, else nothing. Never an invented percent.
export function jobText(j: Job): string {
  if (j.percent !== null && j.percent >= 0) return `${Math.min(100, Math.round(j.percent))}%`;
  return j.step ?? "";
}

export const jobCounts = (jobs: Jobs) => ({ running: jobs.running.length, queued: jobs.queued.length, failed: jobs.failed.length });
