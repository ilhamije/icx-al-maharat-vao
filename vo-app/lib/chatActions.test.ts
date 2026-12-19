import { describe, expect, it } from "vitest";
import type { ProposedAction } from "./chat";
import { actionDraft, afterDecision, afterRefusal, refusalOf, resultOf, shownState, type Refusal } from "./chatActions";
import { dictionaries } from "./i18n";

const proposed: ProposedAction = {
  id: 7,
  kind: "mission",
  state: "proposed",
  result_ref: null,
  expires_at: "2026-12-25T09:00:00Z",
  summary: {
    title: "Call Gulf Builders about the overdue invoices",
    department: "coll",
    owner: "Ahmed Saleh",
    owner_id: "u-1",
    due_at: "2026-12-20T14:00:00Z",
    details: "Three invoices over 60 days.",
    reference: "INV/2026/0042",
    proof_needed: "A note of the call",
  },
};
const reminder: ProposedAction = { id: 8, kind: "reminder", state: "proposed", result_ref: null, expires_at: "2026-12-25T09:00:00Z", summary: { text: "Check the bank", due_at: "2026-12-19T07:00:00Z" } };

describe("the state a card shows", () => {
  const before = new Date("2026-12-18T12:00:00Z");
  const after = new Date("2026-12-25T09:00:00Z");
  it("is the server's, except that a proposal past its 7 days shows as lapsed before anybody taps it", () => {
    expect(shownState(proposed, before)).toBe("proposed");
    expect(shownState(proposed, after)).toBe("expired");
    expect(shownState({ ...proposed, state: "confirmed" }, after)).toBe("confirmed"); // a decided card stays what it is
    expect(shownState({ ...proposed, state: "dismissed" }, before)).toBe("dismissed");
    expect(shownState({ ...proposed, expires_at: "not a time" }, after)).toBe("proposed"); // the server decides then (410)
  });
});

describe("the result of a confirmed card", () => {
  it("opens a mission in its drawer and a reminder on the board's list", () => {
    expect(resultOf("M-12")).toEqual({ no: "M-12", kind: "mission", href: "/missions?m=12" });
    expect(resultOf("R-5")).toEqual({ no: "R-5", kind: "reminder", href: "/missions" });
  });
  it("gives no link rather than a wrong one", () => {
    for (const ref of [null, undefined, "", "M-", "X-3", "M-12a", "m-12", "/missions?m=1"]) expect(resultOf(ref)).toBeNull();
  });
});

describe("a refused confirm or dismiss", () => {
  it("is worded by the server's status", () => {
    expect([404, 409, 410, 403, 422, 500, 0].map((s) => refusalOf(s))).toEqual(["gone", "decided", "expired", "notAllowed", "invalid", "failed", "failed"]);
  });
  it("says the office switched chat actions off only when the server says so, not for any 503", () => {
    expect(refusalOf(503, { detail: { code: "actions_off", message: "Chat actions are switched off" } })).toBe("off");
    for (const body of [null, {}, { detail: "Service Unavailable" }, { detail: { code: "paused" } }]) expect(refusalOf(503, body)).toBe("failed");
  });
  it("marks the card as lapsed on 410", () => {
    expect(afterRefusal(proposed, 410, null).state).toBe("expired");
  });
  it("takes the state another tap already gave it on 409, wherever the answer puts it", () => {
    const done = { state: "confirmed", result_ref: "M-12" };
    for (const body of [{ detail: done }, { detail: { code: "decided", action: done } }, done, { action: done }]) {
      const a = afterRefusal(proposed, 409, body);
      expect(a.state).toBe("confirmed");
      expect(a.result_ref).toBe("M-12");
      expect(a.summary).toEqual(proposed.summary);
    }
  });
  it("reads the number and the saved values from the server's real 409, which has the state both flat and in the nested card", () => {
    const saved = { ...proposed.summary, title: "Call Gulf Builders today" };
    const body = { detail: { code: "decided", state: "confirmed", action: { ...proposed, state: "confirmed", result_ref: "M-12", summary: saved } } };
    const a = afterRefusal(proposed, 409, body);
    expect(a).toMatchObject({ state: "confirmed", result_ref: "M-12" });
    expect(a.summary.title).toBe("Call Gulf Builders today");
    expect(resultOf(a.result_ref)?.href).toBe("/missions?m=12");
    const dismissed = { detail: { code: "decided", state: "dismissed", action: { ...proposed, state: "dismissed" } } };
    expect(afterRefusal(proposed, 409, dismissed)).toMatchObject({ state: "dismissed", result_ref: null });
  });
  it("changes nothing when a 409 says no state, or on any other refusal", () => {
    expect(afterRefusal(proposed, 409, { detail: "Already decided" })).toBe(proposed);
    expect(afterRefusal(proposed, 409, { detail: { state: "something new" } })).toBe(proposed);
    for (const status of [403, 404, 422, 500]) expect(afterRefusal(proposed, status, { detail: { state: "confirmed" } })).toBe(proposed);
  });
});

describe("a card after the server said yes", () => {
  it("reads the action and the number of what was made, flat or under `action`", () => {
    const flat = afterDecision(proposed, "confirm", { ...proposed, state: "confirmed", result_ref: "M-12", mission_id: 12 });
    expect(flat).toMatchObject({ id: 7, state: "confirmed", result_ref: "M-12" });
    const nested = afterDecision(proposed, "confirm", { action: { ...proposed, state: "confirmed", result_ref: null }, mission_id: 12 });
    expect(nested.result_ref).toBe("M-12");
    const made = afterDecision(reminder, "confirm", { ...reminder, state: "confirmed", result_ref: null, reminder_id: 5 });
    expect(made.result_ref).toBe("R-5");
  });
  it("shows the values that were saved after an edit", () => {
    const summary = { ...proposed.summary, title: "Call Gulf Builders today" };
    expect(afterDecision(proposed, "confirm", { ...proposed, state: "confirmed", result_ref: "M-13", summary }).summary.title).toBe("Call Gulf Builders today");
  });
  it("takes the step as done when the answer says no state: the server answered yes", () => {
    expect(afterDecision(proposed, "confirm", null).state).toBe("confirmed");
    expect(afterDecision(proposed, "dismiss", {}).state).toBe("dismissed");
    expect(afterDecision(proposed, "dismiss", { ...proposed, state: "dismissed" })).toEqual({ ...proposed, state: "dismissed" });
  });
});

describe("editing a mission proposal", () => {
  it("opens the mission form with everything the chat prepared, marked as from the chat", () => {
    expect(actionDraft(proposed)).toEqual({
      source: "chat",
      title: "Call Gulf Builders about the overdue invoices",
      detail: "Three invoices over 60 days.",
      department: "coll",
      owner: { id: "u-1", name: "Ahmed Saleh" },
      due_at: "2026-12-20T14:00:00Z",
      reference: "INV/2026/0042",
      evidence_needed: "A note of the call",
    });
  });
  it("leaves a department the board does not know, and a missing owner, for the person to choose", () => {
    const d = actionDraft({ ...proposed, summary: { title: "x", department: "warehouse" } });
    expect(d.department).toBeUndefined();
    expect(d.owner).toBeUndefined();
    expect(d.source).toBe("chat");
  });
});

describe("the card's words", () => {
  it("exist in both languages for every kind and every refusal, and the control tower names the new row", () => {
    const refusals: Refusal[] = ["gone", "decided", "expired", "notAllowed", "invalid", "off", "failed"];
    for (const lang of ["en", "ar"] as const) {
      const a = dictionaries[lang].ask.action;
      expect(Object.keys(a.kind).sort()).toEqual(["mission", "reminder"]);
      for (const r of refusals) expect(a.errors[r], `${lang} ${r}`).toBeTruthy();
      for (const k of ["createdMission", "createdReminder"] as const) expect(a[k], `${lang} ${k}`).toContain("{no}");
      expect(a.until).toContain("{time}");
      const ct = dictionaries[lang].control.autonomy;
      expect(ct.actions.chat_actions).toBeTruthy();
      expect(ct.ev.chat_actions).toContain("{confirmed}");
      expect(ct.ev.chat_actions).toContain("30"); // a 30-day count, like the rows beside it (control.py since30)
      expect(dictionaries[lang].missions.form.fromChat).toBeTruthy(); // shown on a mission card before Confirm
    }
  });
});
