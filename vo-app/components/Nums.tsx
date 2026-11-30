import { splitNums } from "@/lib/nums";

// Numbers in a right-to-left page. In Arabic a date, an amount or a record number read right to left comes out wrong ("10:59 ,30/11/2026",
// "1,150+"), and in some fonts a 0 looks like an 8. Each number is isolated, read left to right, and set in the font for numbers (class "num").

// For HTML text.
export function Nums({ text }: { text: string }) {
  return (
    <>
      {splitNums(text).map((s, i) =>
        s.num ? (
          <bdi key={i} dir="ltr" className="num">{s.text}</bdi>
        ) : (
          s.text
        ),
      )}
    </>
  );
}

// For text inside an SVG (<bdi> is not allowed there).
export function SvgNums({ text }: { text: string }) {
  return (
    <>
      {splitNums(text).map((s, i) =>
        s.num ? (
          <tspan key={i} className="num">{s.text}</tspan>
        ) : (
          s.text
        ),
      )}
    </>
  );
}
