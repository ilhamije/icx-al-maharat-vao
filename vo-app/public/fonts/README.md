# Fonts bundled with the app

Latin parts only (woff2, unchanged from Google Fonts, downloaded 2026-11-30). Arabic is always set in IBM Plex Sans Arabic, which the app loads through
next/font (app/layout.tsx), so none of these needs Arabic glyphs. They are fetched only when a look that uses them is on. Self-hosted on purpose: no
visitor address goes to Google. Declared in app/skins.css.

| File | Font | Used for | Licence |
|---|---|---|---|
| orbitron-latin | Orbitron | Cyberpunk page and section titles only | SIL Open Font License 1.1 |
| jetbrains-mono-latin | JetBrains Mono | numbers (amounts, dates, times, counts, record numbers) in Cyberpunk and Pixel; slashed zero | SIL Open Font License 1.1 |
| pixelify-sans-latin | Pixelify Sans | Pixel text, titles, menu and buttons | SIL Open Font License 1.1 |
| silkscreen-400/700-latin | Silkscreen | Pixel tiny labels | SIL Open Font License 1.1 |
| ibm-plex-mono-400/500-latin | IBM Plex Mono | the audit wall in Calm | SIL Open Font License 1.1 |

Removed 2026-11-30: Changa and Handjet (Handjet drew 0 like 8, which is unsafe for an accounting screen).
