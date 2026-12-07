import { describe, expect, it } from "vitest";
import { escape, INITIAL, reduce, trapsFocus, type WidgetAction, type WidgetState } from "./chatWidget";

const run = (actions: WidgetAction[], available = true, from: WidgetState = INITIAL) => actions.reduce((s, a) => reduce(s, a, available), from);

describe("open, minimize and close", () => {
  it("starts closed, and the round button opens the panel", () => {
    expect(INITIAL.view).toBe("closed");
    expect(run([{ type: "launcher" }]).view).toBe("open");
  });
  it("a second press of the button tucks the panel away, a third brings it back", () => {
    expect(run([{ type: "launcher" }, { type: "launcher" }]).view).toBe("minimized");
    expect(run([{ type: "launcher" }, { type: "launcher" }, { type: "launcher" }]).view).toBe("open");
  });
  it("minimize keeps the panel in the title-bar state, close hides it and resets the large and history views", () => {
    const s = run([{ type: "launcher" }, { type: "toggleExpand" }, { type: "toggleHistory" }]);
    expect(s).toMatchObject({ view: "open", expanded: true, history: true });
    expect(run([{ type: "minimize" }], true, s).view).toBe("minimized");
    expect(run([{ type: "close" }], true, s)).toMatchObject({ view: "closed", expanded: false, history: false });
  });
  it("expand and history do nothing while the panel is not open", () => {
    expect(run([{ type: "toggleExpand" }, { type: "toggleHistory" }])).toEqual(INITIAL);
  });
});

describe("disabled (the office has not switched Ask the Accountant on)", () => {
  it("the button never opens the panel; it shows and hides the note", () => {
    const once = run([{ type: "launcher" }], false);
    expect(once.view).toBe("closed");
    expect(once.notice).toBe(true);
    expect(run([{ type: "launcher" }, { type: "launcher" }], false).notice).toBe(false);
  });
  it("switching it on later opens the panel and clears the note", () => {
    const s = run([{ type: "launcher" }], false);
    expect(reduce(s, { type: "launcher" }, true)).toMatchObject({ view: "open", notice: false });
  });
});

describe("Escape", () => {
  it("does nothing when the panel is not open", () => {
    expect(escape(INITIAL)).toBeNull();
    expect(escape({ ...INITIAL, view: "minimized" })).toBeNull();
  });
  it("leaves the history first, then the large view, then closes", () => {
    const open: WidgetState = { view: "open", expanded: true, history: true, notice: false, docked: false };
    expect(escape(open)).toEqual({ type: "closeHistory" });
    expect(escape({ ...open, history: false })).toEqual({ type: "toggleExpand" });
    expect(escape({ ...open, history: false, expanded: false })).toEqual({ type: "close" });
  });
});

describe("focus trap", () => {
  it("is on only while the panel is open and expanded", () => {
    expect(trapsFocus(INITIAL)).toBe(false);
    expect(trapsFocus({ ...INITIAL, view: "open" })).toBe(false);
    expect(trapsFocus({ ...INITIAL, view: "open", expanded: true })).toBe(true);
    expect(trapsFocus({ ...INITIAL, view: "minimized", expanded: true })).toBe(false);
  });
});

describe("docking into a page", () => {
  it("docks from the open panel, undocks again, and leaves the large view and the history behind", () => {
    const s = run([{ type: "launcher" }, { type: "toggleExpand" }, { type: "toggleHistory" }, { type: "toggleDock" }]);
    expect(s).toMatchObject({ view: "open", docked: true, expanded: false, history: false });
    expect(run([{ type: "toggleDock" }], true, s).docked).toBe(false);
  });
  it("cannot dock a panel that is not open", () => {
    expect(run([{ type: "toggleDock" }]).docked).toBe(false);
  });
  it("closing a docked chat undocks it, so the round button comes back", () => {
    const s = run([{ type: "launcher" }, { type: "toggleDock" }, { type: "close" }]);
    expect(s).toMatchObject({ view: "closed", docked: false });
  });
  it("Escape does not remove a docked chat, but still leaves its history list", () => {
    const docked: WidgetState = { view: "open", expanded: false, history: false, notice: false, docked: true };
    expect(escape(docked)).toBeNull();
    expect(escape({ ...docked, history: true })).toEqual({ type: "closeHistory" });
  });
});
