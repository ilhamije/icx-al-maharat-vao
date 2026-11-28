// The new password: at least 12 characters (the server checks the same), and typed twice the same.
export const MIN_PASSWORD = 12;

export function checkNewPassword(next: string, confirm: string): "ok" | "short" | "mismatch" {
  if (next.length < MIN_PASSWORD) return "short";
  if (next !== confirm) return "mismatch";
  return "ok";
}
