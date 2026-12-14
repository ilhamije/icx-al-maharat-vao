import { describe, expect, it } from "vitest";
import type { ActivityEvent } from "./activity";
import { eventsOf, syncView } from "./officeState";

describe("events of one piece", () => {
  it("takes the recent events of one piece only, at most max", () => {
    const ev = (id: string, n: string): ActivityEvent => ({ id, at: "2026-12-14T09:00:00Z", node: n, type: "sync_run", result: "ok", detail: null });
    expect(eventsOf([ev("a", "worker"), ev("b", "review"), ev("c", "worker")], "worker", 1).map((e) => e.id)).toEqual(["a"]);
    expect(eventsOf([ev("a", "worker"), ev("b", "review"), ev("c", "worker")], "worker").map((e) => e.id)).toEqual(["a", "c"]);
  });
});

describe("sync view", () => {
  it("maps the four API states and says nothing for an unknown or missing one", () => {
    expect(syncView("ok")).toBe("fresh");
    expect(syncView("unproven")).toBe("unproven");
    expect(syncView("stale")).toBe("stale");
    expect(syncView("no_data")).toBe("never");
    expect(syncView(undefined)).toBeNull();
    expect(syncView("whatever")).toBeNull();
  });
});
