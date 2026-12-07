"use client";

import { createContext, useContext, useMemo, useState } from "react";

// A page can offer a place where the chat may be docked (the Dashboard does). The slot is an element the page renders with <ChatDockSlot />;
// the widget draws its panel into it, so the chat sits in the page instead of floating over it. Leaving the page removes the slot, and the chat
// goes back to floating by itself.
type Store = { slot: HTMLElement | null; setSlot: (e: HTMLElement | null) => void };
const Ctx = createContext<Store>({ slot: null, setSlot: () => {} });

export function ChatDockProvider({ children }: { children: React.ReactNode }) {
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const value = useMemo(() => ({ slot, setSlot }), [slot]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useChatDockSlot(): HTMLElement | null {
  return useContext(Ctx).slot;
}

export function ChatDockSlot({ className }: { className?: string }) {
  const { setSlot } = useContext(Ctx);
  return <div className={className} ref={setSlot} />;
}
