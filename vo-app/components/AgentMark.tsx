// The assistant's mark, from the Diwan design (design/Diwan-Handoff/docs/DESIGN-SYSTEM.md, "identity without faces"): a navy disc with a blue
// ring and five white voice bars. The bars breathe slowly while idle and move faster while the assistant is working; both stop for people who
// ask for reduced motion (globals.css). No face, no emoji, no persona name: the product keeps "Ask the Accountant".
const BARS = [
  { x: 8.2, h: 5 },
  { x: 10.6, h: 9 },
  { x: 13, h: 12 },
  { x: 15.4, h: 9 },
  { x: 17.8, h: 5 },
];

export function AgentMark({ size = 22, busy = false }: { size?: number; busy?: boolean }) {
  return (
    <svg className="agent-mark" data-busy={busy ? "true" : undefined} viewBox="0 0 26 26" width={size} height={size} aria-hidden="true" focusable="false">
      <circle cx="13" cy="13" r="11.6" fill="#0f1538" stroke="#4c8dff" strokeWidth="1.8" />
      {BARS.map((b, i) => (
        <rect key={i} x={b.x - 0.8} y={13 - b.h / 2} width="1.6" height={b.h} rx=".8" fill="#ffffff" style={{ animationDelay: `${i * 0.12}s` }} />
      ))}
    </svg>
  );
}
