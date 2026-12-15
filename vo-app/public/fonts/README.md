# Fonts

No font files are bundled here any more. All three fonts load through next/font (app/layout.tsx), which downloads them at build time
and serves them from this app, so no visitor address goes to Google:

| Font | Used for | Licence |
|---|---|---|
| IBM Plex Sans Arabic | all text, Arabic and Latin | SIL Open Font License 1.1 |
| Reem Kufi | page titles (the Diwan design, 2026-12-14) | SIL Open Font License 1.1 |
| IBM Plex Mono | figures, codes and small Latin labels (the Diwan design). Never for Arabic text | SIL Open Font License 1.1 |

Removed 2026-12-14: JetBrains Mono (replaced by IBM Plex Mono with the Diwan look) and Inter (IBM Plex Sans Arabic covers Latin);
earlier the same day Orbitron, Pixelify Sans, Silkscreen and the bundled IBM Plex Mono with the Calm, Cyberpunk and Pixel looks.
Removed 2026-11-30: Changa and Handjet (Handjet drew 0 like 8, which is unsafe for an accounting screen).
