"use client";

import { useI18n } from "@/lib/i18n/provider";
import type { CardStatus } from "@/lib/officeState";

const ICON: Record<CardStatus, string[]> = {
  working: ["M22 12h-4l-3 9L9 3l-3 9H2"],
  attention: ["M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z", "M12 9v4", "M12 17h.01"],
  ok: ["M20 6 9 17l-5-5"],
  quiet: ["M20 6 9 17l-5-5"],
  off: ["M18 6 6 18", "M6 6l12 12"],
  planned: ["M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z", "M12 6v6l4 2"],
};

// The state of a room or a piece, as a word with an icon (never colour alone).
export function StatusMark({ status }: { status: CardStatus }) {
  const { t } = useI18n();
  return (
    <span className={`of-status of-status-${status}`}>
      <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
        {ICON[status].map((d, i) => <path key={i} d={d} />)}
      </svg>
      {t.office.agentsPanel.status[status]}
    </span>
  );
}
