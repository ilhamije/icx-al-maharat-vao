// Numbers in running text. A sentence in Arabic or English can hold a date, a time, an amount or a record number; each of those must be read as
// one unit, left to right, in the font chosen for numbers (--font-num: a slashed-zero mono in Cyberpunk and Pixel, so 0 is never read as 8).
// This only finds them. Drawing is in components/Nums.tsx.
export type Seg = { text: string; num: boolean };

const PATTERN = new RegExp(
  [
    String.raw`\d{1,2}\/\d{1,2}\/\d{4}(?:,\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*[A-Z]{2,4})?)?`, // 30/11/2026, 10:59 AST
    String.raw`\b[A-Z]{2,}(?:-[A-Z]+)*-\d{3,}\b`, // INV-0412, DEMO-PAY-0001
    String.raw`\d{1,2}:\d{2}(?::\d{2})?`, // 09:05, 09:12:30
    String.raw`(?<![\w])[+\-−]?\d[\d,]*(?:\.\d+)?`, // 5,000  +1,150  -300  3.5
  ].join("|"),
  "g",
);

export function splitNums(text: string): Seg[] {
  const out: Seg[] = [];
  let last = 0;
  for (const m of text.matchAll(PATTERN)) {
    const at = m.index ?? 0;
    if (at > last) out.push({ text: text.slice(last, at), num: false });
    out.push({ text: m[0], num: true });
    last = at + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last), num: false });
  return out;
}

// A whole <text> of digits is read left to right, so its anchor means the opposite of what it means in the right-to-left drawing around it:
// where "end" put the right edge of the text at x, it must now say "start" for the left edge. This swaps it, only in a right-to-left page.
export function numAnchor(anchor: "start" | "middle" | "end", rtl: boolean): "start" | "middle" | "end" {
  if (!rtl || anchor === "middle") return anchor;
  return anchor === "start" ? "end" : "start";
}
