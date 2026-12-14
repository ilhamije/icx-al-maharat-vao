import { describe, expect, it } from "vitest";
import { bannerHidden, bannerKey, bannerVisible, canRequest, hasFullLoad, mismatchText, orderedChecks, workerView, type Freshness, type Proof, type SyncStatus } from "./sync";

const f = (state: Freshness["state"]): Freshness => ({ state, data_time: null, stale_since: null, last_run_at: null, last_run_status: null });

describe("banner", () => {
  it("shows only when stale", () => {
    expect(bannerVisible(f("stale"))).toBe(true);
    for (const s of ["no_data", "unproven", "ok"] as const) expect(bannerVisible(f(s))).toBe(false);
    expect(bannerVisible(null)).toBe(false);
  });
  it("stays hidden only for the warning that was hidden: a newer last successful check shows it again", () => {
    const stale = { ...f("stale"), data_time: "2026-12-14T04:05:00Z" };
    expect(bannerHidden(stale, null)).toBe(false); // nothing hidden yet
    expect(bannerHidden(stale, bannerKey(stale))).toBe(true);
    expect(bannerHidden({ ...stale, data_time: "2026-12-15T04:05:00Z" }, bannerKey(stale))).toBe(false); // passed again, then stale again
    const never = f("stale");
    expect(bannerKey(never)).toBe("never");
    expect(bannerHidden(never, bannerKey(stale))).toBe(false);
  });
});

describe("proof display", () => {
  const proof: Proof = {
    ok: false,
    checks: {
      residual: { ok: true, n: 0, mismatches: [] },
      trial_balance: { ok: false, n: 1, mismatches: [{ key: "5", account: "1100 AR", source: [10, 0], mirror: [15, 0] }] },
      errors: { ok: true, n: 0, mismatches: [] },
      counts: { ok: true, n: 0, mismatches: [] },
      extra_check: { ok: true, n: 0, mismatches: [] },
    },
  };
  it("orders the known checks and keeps unknown ones last", () => {
    expect(orderedChecks(proof).map(([n]) => n)).toEqual(["errors", "counts", "trial_balance", "residual", "extra_check"]);
  });
  it("handles no proof", () => {
    expect(orderedChecks(null)).toEqual([]);
  });
  it("writes a mismatch row without hiding anything", () => {
    expect(mismatchText({ key: "5", account: "1100 AR", source: [10, 0], mirror: [15, 0] })).toBe(
      "key: 5, account: 1100 AR, source: [10,0], mirror: [15,0]",
    );
  });
});

describe("worker and Sync now", () => {
  const w = (over: Partial<{ seen_at: string | null; state: string | null; alive: boolean }>) => ({ seen_at: "2026-11-28T10:00:00Z", state: "idle", alive: true, ...over });
  it("tells never, silent, and each live state apart", () => {
    expect(workerView(w({ seen_at: null, state: null, alive: false }))).toBe("never");
    expect(workerView(w({ alive: false }))).toBe("silent");
    expect(workerView(w({ state: "running" }))).toBe("running");
    expect(workerView(w({ state: "unconfigured" }))).toBe("unconfigured");
    expect(workerView(w({ state: "disabled" }))).toBe("disabled");
    expect(workerView(w({}))).toBe("idle");
  });
  const status = (over: Partial<SyncStatus>): SyncStatus =>
    ({ enabled: true, request: null, worker: w({}), runs: [], ...over }) as SyncStatus;
  it("offers Sync now only when it can be accepted", () => {
    expect(canRequest(status({}))).toBe(true);
    expect(canRequest(status({ enabled: false }))).toBe(false);
    expect(canRequest(status({ request: { kind: "full", at: "x" } }))).toBe(false);
    expect(canRequest(status({ worker: w({ state: "running" }) }))).toBe(false);
  });
  it("knows whether a full load has finished", () => {
    expect(hasFullLoad([])).toBe(false);
    expect(hasFullLoad([{ kind: "light", status: "ok" }, { kind: "full", status: "failed" }])).toBe(false);
    expect(hasFullLoad([{ kind: "full", status: "partial" }])).toBe(true);
  });
});
