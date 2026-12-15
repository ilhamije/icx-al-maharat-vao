"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

// The chat lives in a pane beside the sidebar. The Shell draws the pane (an element) and publishes it here as the slot; the chat widget draws its
// panel into that element. The header button flips `open`. The widget itself stays mounted while the pane is closed, so the conversation is kept
// while people move between pages. Whether the pane is open is a per-browser convenience, saved in localStorage and never required.
const OPEN_KEY = "vo_chat_open";

type Store = {
  slot: HTMLElement | null;
  setSlot: (e: HTMLElement | null) => void;
  open: boolean;
  setOpen: (v: boolean) => void;
  toggle: () => void;
  setToggleButton: (e: HTMLButtonElement | null) => void;
  close: () => void; // close from inside the pane (its × or Escape): focus goes back to the header button, never lost in the hidden pane
  pending: string | null; // a question asked from outside the pane (the Office command bar), waiting for the chat to send it
  ask: (q: string) => void;
  takePending: () => string | null;
};
const Ctx = createContext<Store>({
  slot: null, setSlot: () => {}, open: false, setOpen: () => {}, toggle: () => {}, setToggleButton: () => {}, close: () => {}, pending: null, ask: () => {},
  takePending: () => null,
});

export function ChatDockProvider({ children }: { children: React.ReactNode }) {
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const [open, setOpenState] = useState(false);

  // Read after the first paint, so the server and the browser render the same markup.
  useEffect(() => {
    try {
      // On a phone the open pane covers the whole screen, so a saved "open" is not restored there: the page always starts on the page.
      const roomForPane = window.matchMedia?.("(min-width: 801px)").matches ?? true;
      setOpenState(roomForPane && localStorage.getItem(OPEN_KEY) === "1");
    } catch {
      // storage can be blocked: the pane then simply starts closed
    }
  }, []);

  const setOpen = useCallback((v: boolean) => {
    setOpenState(v);
    try {
      localStorage.setItem(OPEN_KEY, v ? "1" : "0");
    } catch {
      // not saved: the pane still works
    }
  }, []);
  const toggle = useCallback(() => setOpen(!open), [open, setOpen]);
  const [toggleButton, setToggleButton] = useState<HTMLButtonElement | null>(null);
  const close = useCallback(() => {
    setOpen(false);
    toggleButton?.focus();
  }, [setOpen, toggleButton]);
  const [pending, setPending] = useState<string | null>(null);
  const ask = useCallback((q: string) => {
    const text = q.trim();
    if (!text) return;
    setPending(text);
    setOpenState(true); // not saved as "open": asking once does not change how the next page load starts
  }, []);
  const takePending = useCallback(() => {
    const q = pending;
    if (q !== null) setPending(null);
    return q;
  }, [pending]);

  const value = useMemo(() => ({ slot, setSlot, open, setOpen, toggle, setToggleButton, close, pending, ask, takePending }),
    [slot, open, setOpen, toggle, close, pending, ask, takePending]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useChatDockSlot(): HTMLElement | null {
  return useContext(Ctx).slot;
}

export function useChatPane(): { open: boolean; setOpen: (v: boolean) => void; toggle: () => void; close: () => void; setToggleButton: (e: HTMLButtonElement | null) => void } {
  const { open, setOpen, toggle, close, setToggleButton } = useContext(Ctx);
  return { open, setOpen, toggle, close, setToggleButton };
}

// Ask the chat a question from anywhere: the pane opens and the chat sends it. The chat takes the question once (takePending).
export function useAskOffice(): (q: string) => void {
  return useContext(Ctx).ask;
}
export function usePendingQuestion(): { pending: string | null; takePending: () => string | null } {
  const { pending, takePending } = useContext(Ctx);
  return { pending, takePending };
}

// The element the Shell renders beside the sidebar. `hidden` while closed: the panel inside it stays mounted.
export function ChatPaneSlot({ className, label }: { className?: string; label: string }) {
  const { setSlot, open } = useContext(Ctx);
  return <aside className={className} ref={setSlot} hidden={!open} aria-label={label} data-open={open} />;
}
