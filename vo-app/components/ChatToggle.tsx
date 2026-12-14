"use client";

import { useEffect } from "react";
import { useChatPane } from "@/lib/chatDock";
import { useI18n } from "@/lib/i18n/provider";

// The header button that opens and closes the chat pane beside the sidebar. Shown only to roles that may use Ask the Accountant (view_dashboards).
// Ctrl K (⌘K on a Mac) opens the pane from any page, as the scope of work's command bar asks ("⌘K from anywhere"); the pane focuses its input.
export function ChatToggle() {
  const { t } = useI18n();
  const { open, setOpen, toggle } = useChatPane();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(true);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [setOpen]);

  return (
    <button type="button" className="chat-toggle" onClick={toggle} aria-expanded={open} title={`${t.ask.title} (Ctrl K)`} aria-keyshortcuts="Control+K Meta+K">
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
      </svg>
      <span className="chat-toggle-text">{t.ask.title}</span>
    </button>
  );
}
