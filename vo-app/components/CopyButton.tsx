"use client";

import { useState } from "react";
import { useI18n } from "@/lib/i18n/provider";

// Copies a short text (a record number). The button says "Copied" for a moment, in words, not only by changing an icon.
export function CopyButton({ text }: { text: string }) {
  const { t } = useI18n();
  const [done, setDone] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    } catch {
      // the clipboard can be blocked (an insecure page, a policy): the number is still on screen to select
    }
  }

  return (
    <button type="button" className="icon-btn" onClick={copy} aria-label={done ? t.findings.copied : t.findings.copy} title={done ? t.findings.copied : t.findings.copy}>
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {done ? <path d="M20 6 9 17l-5-5" /> : (<><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h9" /></>)}
      </svg>
      <span className="sr-only" role="status">{done ? t.findings.copied : ""}</span>
    </button>
  );
}
