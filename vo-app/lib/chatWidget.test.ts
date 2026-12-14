import { describe, expect, it } from "vitest";
import { escape, INITIAL, reduce, type WidgetAction } from "./chatWidget";

const run = (actions: WidgetAction[]) => actions.reduce((s, a) => reduce(s, a), INITIAL);

describe("history list inside the pane", () => {
  it("starts on the conversation, the button toggles the history list", () => {
    expect(INITIAL.history).toBe(false);
    expect(run([{ type: "toggleHistory" }]).history).toBe(true);
    expect(run([{ type: "toggleHistory" }, { type: "toggleHistory" }]).history).toBe(false);
  });
  it("closeHistory leaves the list, and does nothing when it is not showing", () => {
    expect(run([{ type: "toggleHistory" }, { type: "closeHistory" }]).history).toBe(false);
    expect(reduce(INITIAL, { type: "closeHistory" })).toBe(INITIAL);
  });
});

describe("Escape", () => {
  it("leaves the history list first", () => {
    expect(escape({ history: true })).toEqual({ type: "closeHistory" });
  });
  it("otherwise asks the pane to close (null)", () => {
    expect(escape(INITIAL)).toBeNull();
  });
});
