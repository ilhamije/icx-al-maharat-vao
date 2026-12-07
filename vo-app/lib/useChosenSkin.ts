"use client";

import { useSyncExternalStore } from "react";
import { DEFAULT_SKIN, SKIN_EVENT, currentSkin, type Skin } from "./theme";

// The hook of the Dashboard: the chosen mode, repainted when it changes. The server renders Calm (it paints no mode before the page loads).
export function useChosenSkin(): Skin {
  return useSyncExternalStore(
    (cb) => {
      window.addEventListener(SKIN_EVENT, cb);
      return () => window.removeEventListener(SKIN_EVENT, cb);
    },
    () => currentSkin(),
    () => DEFAULT_SKIN,
  );
}
