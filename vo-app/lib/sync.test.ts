import { describe, expect, it } from "vitest";
import { bannerVisible, mismatchText, orderedChecks, type Freshness, type Proof } from "./sync";

const f = (state: Freshness["state"]): Freshness => ({ state, data_time: null, stale_since: null, last_run_at: null, last_run_status: null });

describe("banner", () => {
  it("shows only when stale", () => {
    expect(bannerVisible(f("stale"))).toBe(true);
    for (const s of ["no_data", "unproven", "ok"] as const) expect(bannerVisible(f(s))).toBe(false);
    expect(bannerVisible(null)).toBe(false);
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
