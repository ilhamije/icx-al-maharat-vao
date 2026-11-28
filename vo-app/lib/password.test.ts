import { describe, expect, it } from "vitest";
import { checkNewPassword } from "./password";

describe("new password", () => {
  it("needs 12 characters", () => {
    expect(checkNewPassword("a".repeat(11), "a".repeat(11))).toBe("short");
    expect(checkNewPassword("a".repeat(12), "a".repeat(12))).toBe("ok");
  });
  it("must be typed twice the same", () => {
    expect(checkNewPassword("a".repeat(12), "a".repeat(11) + "b")).toBe("mismatch");
    expect(checkNewPassword("a".repeat(12), "")).toBe("mismatch");
  });
});
