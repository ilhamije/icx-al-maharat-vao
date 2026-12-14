// The state inside the chat pane, as one plain reducer so it is tested without a screen.
//
// The pane itself (open or closed) is owned by the header button and lives in chatDock.tsx. What is left here is only whether the history list
// is showing inside the panel. Closing the pane does not end the conversation: it lives in the widget, which stays mounted.

export type WidgetState = {
  history: boolean; // the history list is showing inside the panel
};

export const INITIAL: WidgetState = { history: false };

export type WidgetAction = { type: "toggleHistory" } | { type: "closeHistory" };

export function reduce(s: WidgetState, a: WidgetAction): WidgetState {
  switch (a.type) {
    case "toggleHistory":
      return { ...s, history: !s.history };
    case "closeHistory":
      return s.history ? { ...s, history: false } : s;
  }
}

// What the Escape key does while the pane is open: leave the history list first, then close the pane (null = close it).
export function escape(s: WidgetState): WidgetAction | null {
  return s.history ? { type: "closeHistory" } : null;
}
