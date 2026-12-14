import { describe, expect, it } from "vitest";
import { formatAmount, formatCompact, formatDate, formatDateTime, formatMoney, formatMonth, formatRelative, odooRecordUrl } from "./format";

describe("money", () => {
  it("always shows the currency and two decimals, in both languages", () => {
    expect(formatMoney("12500.00", "SAR", "en").replace(/\s/g, " ")).toBe("SAR 12,500.00");
    const ar = formatMoney(12500, "SAR", "ar").replace(/[‎‏ \s]/g, "");
    expect(ar).toContain("12,500.00");
    expect(ar).toContain("SAR");
  });
  it("writes the same figure the same way whether it arrives as text, with commas, or as a number", () => {
    const want = formatMoney(12500, "SAR", "en");
    expect(formatMoney("12500", "SAR", "en")).toBe(want);
    expect(formatMoney("12,500.00", "SAR", "en")).toBe(want);
  });
  it("uses the record's currency when it has one, else the default", () => {
    expect(formatMoney(5, "USD", "en")).toContain("USD");
    expect(formatMoney(5, null, "en")).toContain("SAR");
  });
  it("leaves something that is not a number as it is", () => {
    expect(formatMoney("n/a", "SAR", "en")).toBe("n/a");
  });
  it("formats a journal amount without the currency", () => {
    expect(formatAmount("9300", "en")).toBe("9,300.00");
  });
});

describe("dates", () => {
  const iso = "2026-11-28T13:26:04Z"; // 16:26 in Riyadh
  it("in Saudi Arabia shows one time, labelled by country", () => {
    expect(formatDateTime(iso, "en", "Asia/Riyadh")).toBe("28/11/2026, 16:26 Saudi Arabia");
    expect(formatDateTime(iso, "ar", "Asia/Riyadh")).toMatch(/^\u206628\/11\/2026, 16:26 \u2067.+\u2069\u2069$/);
  });
  it("outside Saudi Arabia shows the user's time, then the Saudi time, both labelled by country", () => {
    expect(formatDateTime(iso, "en", "Asia/Jakarta")).toBe("28/11/2026, 20:26 Indonesia · 16:26 Saudi Arabia");
  });
  it("adds the Saudi date only when the day differs", () => {
    expect(formatDateTime("2026-11-28T20:30:00Z", "en", "Asia/Jakarta")).toBe("29/11/2026, 03:30 Indonesia · 28/11/2026, 23:30 Saudi Arabia");
  });
  it("shows one time for a country that shares Saudi time", () => {
    expect(formatDateTime(iso, "en", "Asia/Kuwait")).toBe("28/11/2026, 16:26 Kuwait");
  });
  it("labels an unlisted zone by its offset, never by a guessed place", () => {
    expect(formatDateTime(iso, "en", "Pacific/Chatham")).toBe("29/11/2026, 03:11 GMT+13:45 · 28/11/2026, 16:26 Saudi Arabia");
  });
  it("names the country in Arabic on an Arabic screen", () => {
    const t = formatDateTime(iso, "ar", "Asia/Jakarta");
    expect(t).toContain("إندونيسيا");
    expect(t.startsWith("\u2066") && t.endsWith("\u2069")).toBe(true); // isolated left to right, so the order of the two times holds
    expect(t).toMatch(/\u2067إندونيسيا\u2069 · 16:26 \u2067.+\u2069\u2069$/); // each name is its own isolate, so "name · time name" keeps its order
    expect(formatDateTime(iso, "en", "Asia/Jakarta")).not.toMatch(/[\u2066\u2067]/);
  });
  it("shows just the date", () => {
    expect(formatDate(iso, "en")).toBe("28/11/2026");
  });
  it("does not choke on nothing", () => {
    expect(formatDateTime(null, "en")).toBe("");
    expect(formatDateTime("nonsense", "en")).toBe("");
  });
  const now = new Date("2026-11-28T15:26:04Z");
  it("says how long ago, in the language of the screen", () => {
    expect(formatRelative(iso, "en", now)).toBe("2 hours ago");
    expect(formatRelative("2026-11-28T15:25:30Z", "en", now)).toBe("now");
    expect(formatRelative("2026-11-27T15:26:04Z", "en", now)).toBe("yesterday");
    expect(formatRelative(iso, "ar", now)).toMatch(/ساعت/);
  });
  it("falls back to the date after a month", () => {
    expect(formatRelative("2026-09-01T10:00:00Z", "en", now)).toBe("01/09/2026");
  });
});

describe("record links", () => {
  it("builds the Odoo address from the configured base", () => {
    expect(odooRecordUrl("https://x.odoo.com/", "account.move", 42)).toBe("https://x.odoo.com/web#id=42&model=account.move&view_type=form");
  });
  it("gives nothing when it is not configured, the record is unknown, or the values look wrong", () => {
    expect(odooRecordUrl("", "account.move", 42)).toBeNull();
    expect(odooRecordUrl("https://x.odoo.com", null, 42)).toBeNull();
    expect(odooRecordUrl("https://x.odoo.com", "account.move", null)).toBeNull();
    expect(odooRecordUrl("javascript:alert(1)", "account.move", 1)).toBeNull();
    expect(odooRecordUrl("https://x.odoo.com", "a b;drop", 1)).toBeNull();
  });
});

describe("month labels", () => {
  it("writes a YYYY-MM key as a short month and a two-digit year, in the language of the page", () => {
    expect(formatMonth("2026-11", "en")).toMatch(/Nov/);
    expect(formatMonth("2026-11", "en")).toMatch(/26/);
    expect(formatMonth("2026-11", "ar")).not.toMatch(/Nov/);
    expect(formatMonth("2026-11", "ar")).toMatch(/26/); // Latin digits in both languages
  });
  it("shows anything that is not a month key as it is, never a made-up date", () => {
    expect(formatMonth("none", "en")).toBe("none");
    expect(formatMonth("2026-13", "en")).not.toBe("");
  });
});

describe("compact figures", () => {
  it("writes the scope's short figures with one decimal at most, in Latin digits (the same in both languages)", () => {
    expect(formatCompact(15_412_000)).toBe("15.4M");
    expect(formatCompact(742_300.5)).toBe("742.3K");
    expect(formatCompact(980)).toBe("980");
    expect(formatCompact(-1_250_000)).toBe("-1.3M");
    expect(formatCompact(412_980.75)).toBe("413K");
    expect(formatCompact(2_400_000_000)).toBe("2.4B");
    expect(formatCompact(999.4)).toBe("999.4");
  });
});
