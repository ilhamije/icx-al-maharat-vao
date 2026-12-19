import { ApiError } from "./api";

// Which message a failed sign-in shows. The API answers a wrong name, a wrong password, a switched-off account and a locked account all with
// the same 401, on purpose (vo-api routers/auth.py), so they read the same here. A 429 is a limit in front of the API; a 5xx is the server's
// own fault, not the person's, so it must not say "wrong password" (before 2026-12-20 every API error did); no answer at all is the network.
export type LoginProblem = "invalid" | "tooMany" | "server" | "network";
export function loginProblem(err: unknown): LoginProblem {
  if (!(err instanceof ApiError)) return "network";
  if (err.status === 429) return "tooMany";
  if (err.status >= 500) return "server";
  return "invalid";
}
