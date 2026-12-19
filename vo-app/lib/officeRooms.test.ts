import { describe, expect, it } from "vitest";
import type { ActivityNode } from "./activity";
import { dayPart, firstName, needsCount, needsYou, ROOMS, roomCards, WINGS, roomOf } from "./officeRooms";

const node = (key: string, state: ActivityNode["state"], last_at: string | null = null, count = 0): ActivityNode =>
  ({ key, built: state !== "not_built", state, last_at, count });

describe("roomCards", () => {
  it("has the 19 departments of the scope of work, each in a known wing", () => {
    expect(ROOMS).toHaveLength(19);
    expect(new Set(ROOMS.map((r) => r.id)).size).toBe(19);
    expect(ROOMS.every((r) => WINGS.includes(r.wing))).toBe(true);
  });

  it("lights a room only from built pieces the API lists", () => {
    const rooms = roomCards([node("analyst", "ok", "2026-12-14T08:00:00Z", 3), node("orchestrator", "not_built")]);
    const bi = rooms.find((r) => r.id === "bi")!;
    expect(bi).toMatchObject({ status: "ok", built: ["analyst"], count: 3, lastAt: "2026-12-14T08:00:00Z" });
    expect(rooms.find((r) => r.id === "exec")!.status).toBe("planned"); // the orchestrator is not built: the Executive Office stays dark
    expect(rooms.filter((r) => r.status !== "planned")).toHaveLength(1);
  });

  it("a piece the API does not report as built never lights its room", () => {
    const rooms = roomCards([{ key: "review", built: false, state: "ok", last_at: null, count: 9 }]);
    expect(rooms.find((r) => r.id === "audit")!.status).toBe("planned");
  });

  it("shows the most pressing state of a room's pieces, and its newest event", () => {
    const it = roomCards([
      node("worker", "running", "2026-12-14T08:00:00Z", 2),
      node("mirror", "ok", null, 0),
      node("proof", "attention", "2026-12-14T09:00:00Z", 1),
    ]).find((r) => r.id === "it")!;
    expect(it.status).toBe("attention");
    expect(it.lastAt).toBe("2026-12-14T09:00:00Z");
    expect(it.count).toBe(3);
  });
});

describe("greeting", () => {
  it("picks the part of the day from the local hour", () => {
    expect(dayPart(new Date(2026, 11, 14, 6))).toBe("morning");
    expect(dayPart(new Date(2026, 11, 14, 13))).toBe("afternoon");
    expect(dayPart(new Date(2026, 11, 14, 20))).toBe("evening");
    expect(dayPart(new Date(2026, 11, 14, 2))).toBe("evening");
  });

  it("uses the first name, or the e-mail name when there is no name", () => {
    expect(firstName("  Naeem Al Example ", "x@y")).toBe("Naeem");
    expect(firstName("", "tamer@example.com")).toBe("tamer");
  });
});

describe("needsYou", () => {
  const attention = [
    { key: "review_open", count: 4, path: "/review" },
    { key: "stale", count: null, path: "/sync" },
  ];
  it("sends a reviewer to My queue and counts each finding; a sync problem only for who can open the Sync page", () => {
    const reviewer = needsYou(attention, ["view_dashboards", "view_findings", "decide_findings"]);
    expect(reviewer.find((x) => x.key === "review_open")!.path).toBe("/review");
    expect(needsCount(reviewer)).toBe(4); // the out-of-date copy is not the reviewer's to fix
    const admin = needsYou(attention, ["view_dashboards", "view_findings", "decide_findings", "manage_users"]);
    expect(needsCount(admin)).toBe(5); // 4 findings + 1 sync problem, counted as one thing
  });
  it("leaves out what the role cannot open", () => {
    const items = needsYou(attention, ["view_dashboards"]);
    expect(items.every((x) => x.key !== "review_open")).toBe(true);
  });
});

describe("the room of a piece", () => {
  it("finds the room a piece serves, and none for a piece in no room", () => {
    expect(roomOf("mirror")).toEqual({ id: "it", wing: "plat" });
    expect(roomOf("analyst")).toEqual({ id: "bi", wing: "cmd" });
    expect(roomOf("audit")).toEqual({ id: "audit", wing: "fin" });
    expect(roomOf("scheduler")).toEqual({ id: "pmo", wing: "plat" }); // the routines' runner lights the Mission Office (2026-12-18)
    expect(roomOf("source")).toBeNull();
  });
});
