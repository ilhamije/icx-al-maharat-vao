"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";

// What the person is looking at, so the chat can be asked about it ("this finding"). A page registers it with usePageContext and the widget shows it
// as a chip the person can remove. It is optional: pages without one register nothing, and a removed chip is never sent.
export type PageContext = { kind: "finding"; id: string; label: string };

type Store = { current: PageContext | null; set: (c: PageContext | null) => void };
const Ctx = createContext<Store>({ current: null, set: () => {} });

export function PageContextProvider({ children }: { children: React.ReactNode }) {
  const [current, set] = useState<PageContext | null>(null);
  const value = useMemo(() => ({ current, set }), [current]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

// Called by a page: the context lasts while the page shows that item, and is cleared when the page leaves or shows something else.
export function usePageContext(ctx: PageContext | null): void {
  const { set } = useContext(Ctx);
  const kind = ctx?.kind ?? null;
  const id = ctx?.id ?? null;
  const label = ctx?.label ?? null;
  useEffect(() => {
    set(kind && id && label ? { kind, id, label } : null);
    return () => set(null);
  }, [kind, id, label, set]);
}

export function useCurrentPageContext(): PageContext | null {
  return useContext(Ctx).current;
}
