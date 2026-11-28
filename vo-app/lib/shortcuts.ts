// Keyboard shortcuts on the finding screens. They never fire while the user is typing or holding a modifier key.

export function isTypingTarget(el: EventTarget | null): boolean {
  if (typeof HTMLElement === "undefined" || !(el instanceof HTMLElement)) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

// The key to act on, or null when the event must be left alone.
export function shortcutKey(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "target" | "defaultPrevented">): string | null {
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return null;
  if (isTypingTarget(e.target)) return null;
  return e.key.length === 1 ? e.key.toLowerCase() : e.key;
}

// j and k move through a list of n items; null selection starts at the first (j) or the last (k).
export function stepIndex(current: number, n: number, key: "j" | "k"): number {
  if (n <= 0) return -1;
  if (current < 0) return key === "j" ? 0 : n - 1;
  return Math.min(n - 1, Math.max(0, current + (key === "j" ? 1 : -1)));
}
