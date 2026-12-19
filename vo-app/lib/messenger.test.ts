import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { dictionaries } from "./i18n";
import { dayLabel, firstUnread, follows, matchPeople, mentionAt, mentionsIn, merge, messageTitle, missionDraftOf, sections, segments, titleOf, tomorrowAtNine, type Conversation, type Message } from "./messenger";

const ALI = { id: "1", name: "Ali" }, HASSAN = { id: "2", name: "Ali Hassan" }, NORA = { id: "3", name: "نورة العتيبي" };
const msg = (id: number, over: Partial<Message> = {}): Message => ({
  id, author: ALI, parent_id: null, body: `m${id}`, mentions: [], pinned: false, edited: false, deleted: false, created_at: "2026-12-17T08:00:00Z",
  replies: 0, last_reply_id: null, rev: id, ...over,
});
const conv = (id: number, over: Partial<Conversation> = {}): Conversation => ({
  id, kind: "group", name: `g${id}`, topic: null, other: null, archived: false, muted: false, unread: 0, mentioned: false, last_message_at: null, ...over,
});

describe("merge", () => {
  it("adds what is new, in order, and replaces what changed", () => {
    const out = merge([msg(1), msg(2)], [msg(3), msg(1, { body: "edited", rev: 4 })]);
    expect(out.map((m) => m.body)).toEqual(["edited", "m2", "m3"]);
  });
  it("never brings back an older copy", () => {
    expect(merge([msg(1, { body: "new", rev: 9 })], [msg(1, { body: "old", rev: 1 })])[0].body).toBe("new");
  });
  it("leaves out a changed message from before the loaded part, so no hole opens in the list", () => {
    expect(merge([msg(50)], [msg(3, { rev: 99 }), msg(51)], 50).map((m) => m.id)).toEqual([50, 51]);
  });
});

describe("segments", () => {
  const text = (b: string, who = [ALI, HASSAN]) => segments(b, who).map((s) => `${s.kind}:${s.text}`);
  it("finds names, the longest first, and keeps every character", () => {
    expect(text("hi @Ali Hassan and @Ali!")).toEqual(["text:hi ", "mention:@Ali Hassan", "text: and ", "mention:@Ali", "text:!"]);
  });
  it("links http and https only, without the full stop after it", () => {
    expect(text("see https://a.test/x?y=1. or javascript:alert(1)")).toEqual(["text:see ", "link:https://a.test/x?y=1", "text:. or javascript:alert(1)"]);
    expect(text("ftp://a.test data:text/html,x").every((s) => s.startsWith("text:"))).toBe(true);
  });
  it("a name inside an address stays part of the address", () => {
    expect(text("https://a.test/@Ali")).toEqual(["link:https://a.test/@Ali"]);
  });
  it("loses nothing, whatever is in the text", () => {
    for (const b of ["", "<b>x</b>\n\n", "@", "@Nobody", "https://", "أهلاً @نورة العتيبي https://a.test/ب، شكراً"]) {
      expect(segments(b, [NORA, ALI]).map((s) => s.text).join("")).toBe(b);
    }
  });
});

describe("naming people", () => {
  it("only those whose full name stands after an @", () => {
    expect(mentionsIn("@Ali Hassan, see this", [ALI, HASSAN, NORA])).toEqual(["2"]);
    expect(mentionsIn("مرحبا @نورة العتيبي", [ALI, NORA])).toEqual(["3"]);
    expect(mentionsIn("mail ali@example.com", [ALI])).toEqual([]);
  });
  it("offers names at the caret, not inside an email address", () => {
    expect(mentionAt("hi @ha", 6)).toEqual({ start: 3, query: "ha" });
    expect(mentionAt("@", 1)).toEqual({ start: 0, query: "" });
    expect(mentionAt("a@b", 3)).toBeNull();
    expect(mentionAt("hi @ha there", 12)).toBeNull();
  });
  it("matches the start of any word of a name", () => {
    expect(matchPeople([ALI, HASSAN, NORA], "has").map((p) => p.id)).toEqual(["2"]);
    expect(matchPeople([ALI, NORA], "العت").map((p) => p.id)).toEqual(["3"]);
    expect(matchPeople([ALI, NORA], " ")).toHaveLength(2);
  });
});

describe("the list and the days", () => {
  it("puts the last written first, in each kind, and archived ones apart", () => {
    const s = sections([conv(1, { last_message_at: "2026-12-01T00:00:00Z" }), conv(2, { last_message_at: "2026-12-02T00:00:00Z" }), conv(3), conv(4, { archived: true }), conv(5, { kind: "channel" })]);
    expect(s.map((x) => [x.key, x.items.map((c) => c.id)])).toEqual([["channel", [5]], ["group", [2, 1, 3]], ["archived", [4]]]);
  });
  it("a direct chat carries the other person's name", () => {
    expect(titleOf(conv(1, { kind: "direct", name: null, other: NORA }))).toBe(NORA.name);
  });
  it("says today and yesterday in the reader's own zone", () => {
    const t = dictionaries.en.messenger, now = new Date("2026-12-17T01:00:00Z");
    expect(dayLabel("2026-12-16T22:00:00Z", "en", t, now, "Asia/Riyadh")).toBe("Today"); // 01:00 on the 17th there
    expect(dayLabel("2026-12-16T22:00:00Z", "en", t, now, "Europe/London")).toBe("Yesterday");
    expect(dayLabel("2026-12-01T10:00:00Z", "en", t, now, "Asia/Riyadh")).toBe("01/12/2026");
  });
  it("the name is left out only right after the same person", () => {
    expect(follows(msg(1), msg(2, { created_at: "2026-12-17T08:04:00Z" }))).toBe(true);
    expect(follows(msg(1), msg(2, { created_at: "2026-12-17T08:06:00Z" }))).toBe(false);
    expect(follows(msg(1), msg(2, { author: NORA }))).toBe(false);
    expect(follows(undefined, msg(1))).toBe(false);
  });
  it("the New line stands before the first message of somebody else after my mark", () => {
    const list = [msg(1, { author: NORA }), msg(2), msg(3, { author: NORA }), msg(4, { author: NORA })];
    expect(firstUnread(list, 1, ALI.id)).toBe(3);
    expect(firstUnread(list, 4, ALI.id)).toBeNull();
  });
});

it("message text is drawn as text: no component of the messenger puts HTML in the page", () => {
  for (const f of ["Message", "Conversation", "Details", "View", "Composer", "Dialogs"]) {
    expect(readFileSync(new URL(`../components/Messenger${f}.tsx`, import.meta.url), "utf8")).not.toContain("dangerouslySetInnerHTML");
  }
});

describe("turning a message into work", () => {
  const msg = { id: 42, author: { id: "u1", name: "Khalid" }, parent_id: null, body: "  Please call Al-Rawabi before Thursday.\nThey promised 12,000.  ",
    mentions: [], pinned: false, edited: false, deleted: false, created_at: "2026-12-19T08:00:00Z", replies: 0, last_reply_id: null, rev: 1 };
  it("fills the mission form from the message and links it, without the conversation's name", () => {
    const d = missionDraftOf(msg, "From {name} in the messenger, {when}.", "19 Dec, 11:00");
    expect(d).toEqual({
      title: "Please call Al-Rawabi before Thursday.",
      detail: "Please call Al-Rawabi before Thursday.\nThey promised 12,000.\n\nFrom Khalid in the messenger, 19 Dec, 11:00.",
      source: "message", message_id: 42,
    });
  });
  it("takes the first sentence as the title, in English and Arabic, and cuts a long one at a word", () => {
    expect(messageTitle("Al-Rawabi promised to pay on Thursday. Someone needs to call them.")).toBe("Al-Rawabi promised to pay on Thursday.");
    expect(messageTitle("هل وصلت الحاوية؟ أحتاج الجواب اليوم")).toBe("هل وصلت الحاوية؟");
    expect(messageTitle("Pay 12.5 percent today")).toBe("Pay 12.5 percent today"); // a point inside a number ends nothing
    expect(messageTitle("First line without a stop\nsecond line")).toBe("First line without a stop");
    const long = messageTitle("word ".repeat(80));
    expect(long.length).toBeLessThanOrEqual(100);
    expect(long.endsWith("word…")).toBe(true);
  });
  it("suggests tomorrow at nine, on the person's clock", () => {
    expect(tomorrowAtNine(new Date(2026, 11, 19, 22, 30))).toBe("2026-12-20T09:00");
    expect(tomorrowAtNine(new Date(2026, 11, 31, 8, 0))).toBe("2027-01-01T09:00");
  });
});
