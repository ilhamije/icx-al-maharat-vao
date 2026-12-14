// Icons from the scope of work (Al-Maharat-Virtual-Office-Scope-of-Work_december.html, its own SVG set), so the app and the scope look alike.
// Line icons on a 24 grid, drawn with currentColor; aria-hidden: the text beside an icon always says what it means.

const P: Record<string, string> = {
  "briefcase": "<rect x=\"3\" y=\"7\" width=\"18\" height=\"13\" rx=\"3\"/><path d=\"M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3 13h18\"/>",
  "pen": "<path d=\"m4 20 1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19z\"/>",
  "chart": "<path d=\"M4 20V4\"/><path d=\"M4 20h16\"/><path d=\"m7.5 15 3.5-4 3 2.5 4.5-6\"/>",
  "tag": "<path d=\"M3 12V4.5A1.5 1.5 0 0 1 4.5 3H12l9 9-9 9z\"/><circle cx=\"8\" cy=\"8\" r=\"1.4\"/>",
  "headset": "<path d=\"M4 14v-2a8 8 0 0 1 16 0v2\"/><rect x=\"3\" y=\"14\" width=\"4\" height=\"6\" rx=\"2\"/><rect x=\"17\" y=\"14\" width=\"4\" height=\"6\" rx=\"2\"/><path d=\"M19 20a4 4 0 0 1-4 2h-2\"/>",
  "coin": "<circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M14.8 9.2c-.5-.9-1.5-1.4-2.8-1.4-1.6 0-2.8.8-2.8 2s1.1 1.7 2.8 2.1 2.8.9 2.8 2.1-1.2 2-2.8 2c-1.3 0-2.4-.5-2.9-1.5M12 6v1.8M12 16.2V18\"/>",
  "megaphone": "<path d=\"M3 11v2a1 1 0 0 0 1 1h2l5 4V6L6 10H4a1 1 0 0 0-1 1z\"/><path d=\"M15 8.5a4.5 4.5 0 0 1 0 7M18 6a8 8 0 0 1 0 12\"/>",
  "cart": "<path d=\"M3 4h2.5l2 11h10.5l2-8H6.5\"/><circle cx=\"9\" cy=\"19.5\" r=\"1.4\"/><circle cx=\"17\" cy=\"19.5\" r=\"1.4\"/>",
  "ship": "<path d=\"M3 17l2 3h14l2-3-9-3z\"/><path d=\"M12 14V4l6 5h-6M7 11h3\"/>",
  "warehouse": "<path d=\"M3 20V9l9-5 9 5v11\"/><path d=\"M7 20v-7h10v7M7 16.5h10\"/>",
  "truck": "<path d=\"M2.5 6.5h11v10h-11zM13.5 10h4l3.5 3.5v3h-7.5\"/><circle cx=\"7\" cy=\"18\" r=\"1.8\"/><circle cx=\"17\" cy=\"18\" r=\"1.8\"/>",
  "file": "<path d=\"M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z\"/><path d=\"M14 3v5h5M9 13h6M9 17h6\"/>",
  "shield": "<path d=\"M12 3 4.5 6v5.6c0 4.4 3.1 7.8 7.5 9.4 4.4-1.6 7.5-5 7.5-9.4V6z\"/><path d=\"m9 12 2.2 2.2L15.5 10\"/>",
  "cash": "<rect x=\"3\" y=\"6.5\" width=\"18\" height=\"11\" rx=\"2.5\"/><circle cx=\"12\" cy=\"12\" r=\"2.6\"/>",
  "users": "<circle cx=\"9\" cy=\"8.5\" r=\"3.3\"/><path d=\"M2.8 20a6.2 6.2 0 0 1 12.4 0\"/><path d=\"M16 5.6a3.2 3.2 0 0 1 0 5.8M18 14.2a6 6 0 0 1 3.2 5.8\"/>",
  "scale": "<path d=\"M12 3v18M6 21h12M4 7h16\"/><path d=\"m4 7-2.5 6a3 3 0 0 0 5 0zM20 7l-2.5 6a3 3 0 0 0 5 0z\"/>",
  "server": "<rect x=\"3.5\" y=\"4\" width=\"17\" height=\"6.5\" rx=\"2\"/><rect x=\"3.5\" y=\"13.5\" width=\"17\" height=\"6.5\" rx=\"2\"/><path d=\"M7 7.2h.01M7 16.7h.01\"/>",
  "board": "<rect x=\"3.5\" y=\"4\" width=\"5\" height=\"16\" rx=\"1.5\"/><rect x=\"10\" y=\"4\" width=\"5\" height=\"10\" rx=\"1.5\"/><rect x=\"16.5\" y=\"4\" width=\"4\" height=\"13\" rx=\"1.5\"/>",
  "hex": "<path d=\"M12 2.5 20.5 7.5v9L12 21.5 3.5 16.5v-9z\"/><path d=\"M8.5 9.5v5l3.5 2 3.5-2v-5L12 7.5z\"/>",
  "spark": "<path d=\"M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18\"/>",
  "check": "<path d=\"m5 12.5 4.2 4.2L19 7\"/>",
  "alert": "<path d=\"M12 3.5 21.5 20h-19z\"/><path d=\"M12 10v4.5M12 17.4v.1\"/>",
  "clock": "<circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M12 7.5V12l3 2\"/>",
  "lock": "<rect x=\"5\" y=\"10.5\" width=\"14\" height=\"10\" rx=\"2.5\"/><path d=\"M8 10.5V8a4 4 0 0 1 8 0v2.5\"/>",
  "refresh": "<path d=\"M20 6v5h-5M4 18v-5h5\"/><path d=\"M19 11a7.5 7.5 0 0 0-13-3.5L4 9.5M5 13a7.5 7.5 0 0 0 13 3.5l2-2\"/>",
  "link": "<path d=\"M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1\"/><path d=\"M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1\"/>",
  "sun": "<circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M18.7 5.3l-1.8 1.8M7.1 16.9l-1.8 1.8\"/>",
  "moon": "<path d=\"M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z\"/>",
  "cpu": "<rect x=\"6\" y=\"6\" width=\"12\" height=\"12\" rx=\"2.5\"/><rect x=\"9.5\" y=\"9.5\" width=\"5\" height=\"5\" rx=\"1\"/><path d=\"M9 2.5v3M15 2.5v3M9 18.5v3M15 18.5v3M2.5 9h3M2.5 15h3M18.5 9h3M18.5 15h3\"/>",
  "db": "<ellipse cx=\"12\" cy=\"5.5\" rx=\"7.5\" ry=\"2.8\"/><path d=\"M4.5 5.5v6.5c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8V5.5M4.5 12v6.5c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8V12\"/>",
  "layers": "<path d=\"m12 3 9 5-9 5-9-5z\"/><path d=\"m3 12.5 9 5 9-5\"/>",
  "eye": "<path d=\"M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>",
  "arrow": "<path d=\"M5 12h14M13 6l6 6-6 6\"/>",
};

export type IconName = keyof typeof P;
export const hasIcon = (n: string): boolean => n in P;

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const body = P[name];
  if (!body) return null;
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"
      aria-hidden="true" focusable="false" dangerouslySetInnerHTML={{ __html: body }} />
  );
}
