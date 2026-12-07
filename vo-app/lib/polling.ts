"use client";

import { useEffect, useRef } from "react";

const MAX_BACKOFF = 4;

const hidden = () => document.visibilityState === "hidden";

// Wait before the next poll: the normal interval, doubled after each failed poll, never more than 4 times as long.
export function nextDelay(base: number, failures: number): number {
  return base * Math.min(2 ** Math.max(0, failures), MAX_BACKOFF);
}

// Runs `task` now and then every `ms` while the tab is visible.
// - A hidden tab stops polling; coming back runs it again at once.
// - `task` returns false when it failed: the wait doubles (up to 4x) until it succeeds.
// - Leaving the page cancels the timer and ignores a poll still in flight.
export function usePolling(task: () => Promise<boolean | void>, ms: number) {
  const ref = useRef(task);
  useEffect(() => { ref.current = task; });

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    let running = false;

    const stop = () => { if (timer) clearTimeout(timer); timer = undefined; };
    const tick = async () => {
      stop();
      if (!alive || running || hidden()) return;
      running = true;
      try { failures = (await ref.current()) === false ? failures + 1 : 0; }
      catch { failures += 1; }
      running = false;
      if (alive && !hidden()) timer = setTimeout(tick, nextDelay(ms, failures));
    };
    const onVisibility = () => {
      if (hidden()) stop();
      else if (!timer && !running) void tick();
    };

    void tick();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      alive = false;
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [ms]);
}
