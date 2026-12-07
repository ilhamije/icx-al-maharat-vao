"use client";

import { ServerError } from "@/components/ErrorPage";

// 500 inside the app: the menu stays, only the page is replaced.
export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <ServerError error={error} reset={reset} />;
}
