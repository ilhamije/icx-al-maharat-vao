"use client";

import { NotFound } from "@/components/NotFound";

// Any address that is not a built screen. Screens that are not built yet are not in the menu (lib/screens.ts, `built`),
// so there is no "coming soon" page: flip `built` to true and add the screen's own page instead.
export default function UnknownScreen() {
  return <NotFound />;
}
