// The state of the floating chat widget as one plain reducer, so open, minimized, expanded and disabled are tested without a screen.
//
// Views:  closed (only the round button)  ·  open (the panel)  ·  minimized (just the panel's title bar, the conversation is kept).
// Closing does not end the conversation either: it lives in the widget, which stays mounted while people move between pages.

export type WidgetState = {
  view: "closed" | "open" | "minimized";
  expanded: boolean; // the large view for long answers; on a phone the panel is always full screen
  history: boolean; // the history list is showing inside the panel
  notice: boolean; // "not switched on" note, shown when the disabled button is pressed
  docked: boolean; // the panel sits inside a page that offers a place for it (the Dashboard) instead of floating; it floats again when the page has none
};

export const INITIAL: WidgetState = { view: "closed", expanded: false, history: false, notice: false, docked: false };

export type WidgetAction =
  | { type: "launcher" } // the round button
  | { type: "minimize" }
  | { type: "close" }
  | { type: "toggleExpand" }
  | { type: "toggleHistory" }
  | { type: "toggleDock" }
  | { type: "closeHistory" };

// `available` = the office has switched Ask the Accountant on. While it is not, the button stays visible but only shows the note.
export function reduce(s: WidgetState, a: WidgetAction, available: boolean): WidgetState {
  switch (a.type) {
    case "launcher":
      if (!available) return { ...s, notice: !s.notice };
      if (s.view === "open") return { ...s, view: "minimized", notice: false }; // the button toggles: a second press tucks the panel away
      return { ...s, view: "open", notice: false };
    case "minimize":
      return s.view === "open" ? { ...s, view: "minimized" } : s;
    case "close":
      return { ...s, view: "closed", expanded: false, history: false, notice: false, docked: false };
    case "toggleExpand":
      return s.view === "open" ? { ...s, expanded: !s.expanded } : s;
    case "toggleDock": // only from the open panel; docking leaves the large view and the history list behind
      return s.view === "open" ? { ...s, docked: !s.docked, expanded: false, history: false } : s;
    case "toggleHistory":
      return s.view === "open" ? { ...s, history: !s.history } : s;
    case "closeHistory":
      return s.history ? { ...s, history: false } : s;
  }
}

// What the Escape key does, most inner first: leave the history list, then shrink the large view, then close the panel.
export function escape(s: WidgetState): WidgetAction | null {
  if (s.view !== "open") return null;
  if (s.history) return { type: "closeHistory" };
  if (s.docked) return null; // a docked chat is part of the page: Escape does not remove it
  if (s.expanded) return { type: "toggleExpand" };
  return { type: "close" };
}

// Focus is trapped inside the panel only while it is expanded (it then covers most of the page).
export const trapsFocus = (s: WidgetState): boolean => s.view === "open" && s.expanded;
