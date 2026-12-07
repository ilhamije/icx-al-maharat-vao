import { describe, expect, it } from "vitest";
import { jobCounts, jobText, runningByAgent, type Job, type Jobs } from "./jobs";

const job = (o: Partial<Job>): Job => ({ id: "1", process: "sync", agent: "worker", tool: null, state: "running", step: null, done: 0, total: null, percent: null,
  created_at: "2026-12-05T10:00:00Z", started_at: null, finished_at: null, error: null, ...o });
const jobs = (o: Partial<Jobs>): Jobs => ({ queued: [], running: [], failed: [], done: [], window_hours: 24, ...o });

describe("jobs", () => {
  it("shows the percent only when the job gave one", () => expect(jobText(job({ percent: 40, step: "read" }))).toBe("40%"));
  it("shows the step when there is no percent", () => expect(jobText(job({ step: "read_rows" }))).toBe("read_rows"));
  it("shows nothing when there is neither", () => expect(jobText(job({}))).toBe(""));
  it("keeps the oldest running job of a piece", () => {
    const m = runningByAgent(jobs({ running: [job({ id: "a" }), job({ id: "b" }), job({ id: "c", agent: "mirror" })] }));
    expect(m.worker.id).toBe("a");
    expect(m.mirror.id).toBe("c");
  });
  it("copes with no data", () => expect(runningByAgent(null)).toEqual({}));
  it("counts", () => expect(jobCounts(jobs({ running: [job({})], queued: [job({}), job({})] }))).toEqual({ running: 1, queued: 2, failed: 0 }));
});
