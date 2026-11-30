import { fill } from "./findings";
import type { Lang } from "./i18n";

// Counted sentences ("1 finding waits", "2 findings wait"). English has two forms; Arabic has six (zero, one, two, few, many, other), so a
// string written as "{n} finding(s)" is wrong in both. The form comes from the browser's own plural rules for the page language.
export type Forms = { zero?: string; one?: string; two?: string; few?: string; many?: string; other: string };

export function pluralForm(lang: Lang, n: number): Intl.LDMLPluralRule {
  return new Intl.PluralRules(lang).select(n);
}

// A sentence with a count. A plain string has no count in it and is returned as it is.
export function countText(text: string | Forms, n: number, lang: Lang, extra: Record<string, string | number> = {}): string {
  const template = typeof text === "string" ? text : (text[pluralForm(lang, n)] ?? text.other);
  return fill(template, { n, ...extra });
}
