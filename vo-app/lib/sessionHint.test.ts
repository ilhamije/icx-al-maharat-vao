import { describe, expect, it } from "vitest";
import { needsLogin } from "./sessionHint";

describe("needsLogin", () => {
  it("sends a visitor with no hint from an app page to sign-in", () => {
    expect(needsLogin("/office", false)).toBe(true);
    expect(needsLogin("/", false)).toBe(true);
    expect(needsLogin("/review", false)).toBe(true);
  });
  it("lets a visitor with a hint through", () => expect(needsLogin("/office", true)).toBe(false));
  it("never redirects the sign-in page or the files the browser fetches", () => {
    for (const p of ["/login", "/login/", "/_next/static/a.js", "/icon.svg", "/manifest.webmanifest", "/favicon.ico"]) expect(needsLogin(p, false)).toBe(false);
  });
  it("does not treat a look-alike path as the sign-in page", () => expect(needsLogin("/loginx", false)).toBe(true));
});
