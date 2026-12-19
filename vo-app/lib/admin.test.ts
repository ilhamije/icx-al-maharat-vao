import { describe, expect, it } from "vitest";
import { adminErrorMessage } from "./admin";
import { en } from "./i18n/en";

const t = en.admin.errors;

describe("adminErrorMessage", () => {
  it("duplicate email", () => expect(adminErrorMessage(409, "Email already exists", t)).toBe(t.duplicate));
  it("handle already taken", () =>
    expect(adminErrorMessage(409, "Another account already signs in as 'naeem' (the part before the @)", t)).toBe(t.handleTaken));
  it("short password", () =>
    expect(adminErrorMessage(422, "Password must be at least 12 characters", t)).toBe(t.passwordShort));
  it("invalid email (field error list)", () =>
    expect(adminErrorMessage(422, [{ loc: ["body", "email"] }], t)).toBe(t.invalidEmail));
  it("self change", () =>
    expect(adminErrorMessage(400, "You cannot deactivate yourself or change your own role", t)).toBe(t.self));
  it("anything else", () => expect(adminErrorMessage(500, null, t)).toBe(t.generic));
});
