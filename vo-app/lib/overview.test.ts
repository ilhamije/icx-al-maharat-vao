import { describe, expect, it } from "vitest";
import { severityLink, syncTile } from "./overview";

describe("overview", () => {
  it("links each severity to the filtered list", () => {
    expect(severityLink("high")).toBe("/alerts?severity=high");
  });
  it("says nothing until the freshness is known, and maps the states", () => {
    expect(syncTile(null)).toBeNull();
    const f = (state: "no_data" | "unproven" | "ok" | "stale") => ({ state, data_time: null, stale_since: null, last_run_at: null, last_run_status: null });
    expect(syncTile(f("no_data"))).toBe("none");
    expect(syncTile(f("ok"))).toBe("ok");
    expect(syncTile(f("stale"))).toBe("stale");
    expect(syncTile(f("unproven"))).toBe("unproven");
  });
});
