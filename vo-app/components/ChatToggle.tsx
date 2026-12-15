"use client";

import { useEffect } from "react";
import { AgentMark } from "@/components/AgentMark";
import { useChatPane } from "@/lib/chatDock";
import { useI18n } from "@/lib/i18n/provider";

// The header button that opens and closes the chat pane beside the sidebar. Shown only to roles that may use Ask the Accountant (view_dashboards).
// Ctrl K (⌘K on a Mac) opens the pane from any page, as the scope of work's command bar asks ("⌘K from anywhere"); the pane focuses its input.
export function ChatToggle() {
  const { t } = useI18n();
  const { open, setOpen, toggle, setToggleButton } = useChatPane();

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
    <button ref={setToggleButton} type="button" className="chat-toggle" onClick={toggle} aria-expanded={open} title={`${t.ask.title} (Ctrl K)`} aria-keyshortcuts="Control+K Meta+K">
      <AgentMark size={22} />
      <span className="chat-toggle-text">{t.ask.title}</span>
    </button>
  );
}
