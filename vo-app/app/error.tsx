"use client";

import { ServerError } from "@/components/ErrorPage";

// 500 outside the app shell (the sign-in area): a full-window page.
export default function RootError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <ServerError error={error} reset={reset} embedded={false} />;
}
