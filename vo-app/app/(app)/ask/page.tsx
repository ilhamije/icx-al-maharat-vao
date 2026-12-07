"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

// This screen was merged into the Dashboard (2026-12-06). The old address still works: it goes to the Dashboard.
export default function Moved() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/dashboard");
  }, [router]);
  return null;
}
