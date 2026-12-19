// The sign-in page's picture (2026-12-20, from Ilham's references: one strong visual, a night-blue field, a dotted wave). Diwan's "one lit
// thing": the office's mark in the middle, lit, with the five units of the floor circling it in their colours (command, revenue, supply,
// finance, platform: DESIGN-SYSTEM.md), and a wave of dots under it. No faces, no stock people. Decorative only: hidden from screen readers.
// The orbits and the bars stop for people who ask for reduced motion (globals.css).

const UNITS = [
  { ring: 150, color: "var(--wing-cmd)", start: 20, cls: "lv-o1" },
  { ring: 150, color: "var(--wing-plat)", start: 200, cls: "lv-o1" },
  { ring: 112, color: "var(--wing-rev)", start: 110, cls: "lv-o2" },
  { ring: 112, color: "var(--wing-fin)", start: 290, cls: "lv-o2" },
  { ring: 76, color: "var(--wing-sup)", start: 60, cls: "lv-o3" },
];
const BARS = [
  { x: -19, h: 22 },
  { x: -9.5, h: 38 },
  { x: 0, h: 52 },
  { x: 9.5, h: 38 },
  { x: 19, h: 22 },
];

export function LoginOrbit({ size = 360 }: { size?: number }) {
  return (
    <svg className="lv-orbit" viewBox="0 0 400 400" width={size} height={size} aria-hidden="true" focusable="false">
      <defs>
        <radialGradient id="lv-glow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#4c8dff" stopOpacity=".42" />
          <stop offset="45%" stopColor="#4c8dff" stopOpacity=".12" />
          <stop offset="100%" stopColor="#4c8dff" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle cx="200" cy="200" r="190" fill="url(#lv-glow)" />
      {[150, 112, 76].map((r, i) => (
        <circle key={r} cx="200" cy="200" r={r} fill="none" className="lv-ring" strokeDasharray={i === 0 ? "2 7" : undefined} />
      ))}
      {UNITS.map((u, i) => (
        <g key={i} transform={`rotate(${u.start} 200 200)`}>
          <g className={`lv-spin ${u.cls}`}>
            <circle cx={200 + u.ring} cy="200" r="7" fill={u.color} />
            <circle cx={200 + u.ring} cy="200" r="13" fill={u.color} opacity=".18" />
          </g>
        </g>
      ))}
      <circle cx="200" cy="200" r="52" fill="#0f1538" stroke="#4c8dff" strokeWidth="4" />
      <g className="agent-mark">
        {BARS.map((b, i) => (
          <rect key={i} x={200 + b.x - 3} y={200 - b.h / 2} width="6" height={b.h} rx="3" fill="#ffffff" style={{ animationDelay: `${i * 0.12}s` }} />
        ))}
      </g>
    </svg>
  );
}

// A field of dots that rises and falls like a wave, drawn once (no animation): rows of dots shifted on a sine, smaller and fainter towards
// the back. Fills the width of its box.
const COLS = 64;
const ROWS = 9;
const DOTS = Array.from({ length: COLS * ROWS }, (_, k) => {
  const c = k % COLS;
  const r = Math.floor(k / COLS);
  const y = 40 + r * 11 + Math.sin(c * 0.22 + r * 0.45) * 16 + Math.sin(c * 0.07) * 10;
  return { cx: c * 10 + 5, cy: Math.round(y * 10) / 10, r: Math.round((0.8 + r * 0.2) * 100) / 100, o: Math.round((0.24 + r * 0.09) * 100) / 100 };
});

export function LoginWave() {
  return (
    <svg className="lv-wave" viewBox="0 0 640 170" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      {DOTS.map((d, i) => <circle key={i} cx={d.cx} cy={d.cy} r={d.r} opacity={d.o} />)}
    </svg>
  );
}
