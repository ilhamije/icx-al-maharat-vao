// The search and the status filter of every list page (Automation pages and any later list). Plain functions, so they are tested without a screen.

// Lower-case and drop Arabic marks, so "مُحاسب" and "محاسب" match and "Sync" matches "sync". Digits are left as they are.
export function norm(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[ً-ٰٟـ]/g, "") // tashkeel, superscript alef, tatweel
    .replace(/[̀-ͯ]/g, "") // Latin accents
    .trim();
}

// Every word of the query must appear somewhere in the row's text (any order). An empty query matches everything.
export function matches(text: string, query: string): boolean {
  const words = norm(query).split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  const hay = norm(text);
  return words.every((w) => hay.includes(w));
}

export function filterRows<R>(rows: readonly R[], query: string, status: string, textOf: (r: R) => string, statusOf?: (r: R) => string): R[] {
  return rows.filter((r) => (!status || !statusOf || statusOf(r) === status) && matches(textOf(r), query));
}
