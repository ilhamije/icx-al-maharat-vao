import { describe, expect, it } from "vitest";
import { agingBars, bucketAmount, daysTone, missingOf } from "./receivables";

describe("accounting & collections", () => {
  it("draws the four overdue buckets in their order, each against the largest, and keeps an empty one in its place", () => {
    const bars = agingBars([
      { key: "not_due", amount: 9000, documents: 4 },
      { key: "over_90", amount: 1000, documents: 2 },
      { key: "1_30", amount: 4000, documents: 3 },
      { key: "no_due_date", amount: 400, documents: 1 },
    ]);
    expect(bars).toEqual([
      { key: "1_30", amount: 4000, documents: 3, pct: 100 },
      { key: "31_60", amount: 0, documents: 0, pct: 0 },
      { key: "61_90", amount: 0, documents: 0, pct: 0 },
      { key: "over_90", amount: 1000, documents: 2, pct: 25 },
    ]);
  });

  it("draws nothing for nothing overdue, and a negative bucket (credit notes larger than invoices) as zero", () => {
    expect(agingBars([]).every((b) => b.pct === 0 && b.amount === 0)).toBe(true);
    expect(agingBars([{ key: "1_30", amount: -50, documents: 1 }])[0]).toEqual({ key: "1_30", amount: 0, documents: 1, pct: 0 });
  });

  it("reads one bucket, zero when it is not there", () => {
    expect(bucketAmount([{ key: "not_due", amount: 5000, documents: 4 }], "not_due")).toBe(5000);
    expect(bucketAmount([], "not_due")).toBe(0);
  });

  it("tones the days at the aging's first edge, 30 days", () => {
    expect(daysTone(1)).toBe("warn");
    expect(daysTone(30)).toBe("warn");
    expect(daysTone(31)).toBe("bad");
  });

  it("names only what it knows is missing", () => {
    expect(missingOf({ not_available: ["reminders", "something_new", "receipts"] })).toEqual(["receipts", "reminders"]);
  });
});
