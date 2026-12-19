import type { Messages } from "./i18n";

export const ROLES = ["owner", "management", "reviewer", "auditor", "icx_admin", "staff"] as const;
export type RoleKey = (typeof ROLES)[number];

export type AdminUser = {
  id: string;
  email: string;
  full_name: string;
  role: RoleKey;
  language: "ar" | "en";
  is_active: boolean;
};

export const MIN_PASSWORD = 12;

// Turns an API failure into a message the user can act on. `detail` is vo-api's error text.
export function adminErrorMessage(
  status: number,
  detail: unknown,
  t: Messages["admin"]["errors"],
): string {
  const text = typeof detail === "string" ? detail.toLowerCase() : "";
  if (status === 409) return text.includes("before the @") ? t.handleTaken : t.duplicate; // the handle signs in, so it is unique (vo-api app/logins.py)
  if (status === 400 && text.includes("yourself")) return t.self;
  if (status === 422) {
    if (text.includes("password")) return t.passwordShort;
    return t.invalidEmail; // pydantic sends a list for field errors; email is the one a user can get wrong
  }
  return t.generic;
}
