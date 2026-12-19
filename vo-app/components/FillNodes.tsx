import { Fragment } from "react";

// A translated sentence whose blanks are elements, not plain text (fill() in lib/findings.ts is for plain text): "from {routine}" with the
// routine's number kept left to right in an Arabic sentence, or a name inside a sentence. {key} is replaced by values[key]; an unknown key by
// nothing, as fill() does.
export function FillNodes({ text, values }: { text: string; values: Record<string, React.ReactNode> }) {
  const parts = text.split(/\{(\w+)\}/);
  return <>{parts.map((p, i) => (i % 2 === 1 ? <Fragment key={i}>{values[p] ?? ""}</Fragment> : p))}</>;
}

// A routine's number ("R-12") or a mission's ("M-12"): one unit read left to right, in the number font, inside text of either direction.
export function RecordNo({ text }: { text: string }) {
  return <bdi dir="ltr" className="num">{text}</bdi>;
}
