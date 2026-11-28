"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Overview } from "@/components/Overview";
import { useAuth } from "@/lib/auth";
import { homeFor } from "@/lib/screens";

export default function Home() {
  const { me } = useAuth();
  const router = useRouter();
  const overview = !!me?.capabilities.includes("view_findings");
  useEffect(() => {
    // roles without findings (the ICX admin) have no overview: send them to their first screen
    if (me && !overview) router.replace(homeFor(me.capabilities));
  }, [me, overview, router]);
  return overview ? <Overview /> : null;
}
