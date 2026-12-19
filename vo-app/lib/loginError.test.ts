import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { loginProblem } from "./loginError";

describe("the sign-in message", () => {
  it("a 401 or 422 is a wrong name or password", () => {
    expect(loginProblem(new ApiError(401, "x"))).toBe("invalid");
    expect(loginProblem(new ApiError(422, "x"))).toBe("invalid");
  });
  it("a server fault is not blamed on the person", () => {
    expect(loginProblem(new ApiError(500, "x"))).toBe("server");
    expect(loginProblem(new ApiError(502, "x"))).toBe("server");
  });
  it("too many tries, and no answer at all", () => {
    expect(loginProblem(new ApiError(429, "x"))).toBe("tooMany");
    expect(loginProblem(new TypeError("Failed to fetch"))).toBe("network");
  });
});
