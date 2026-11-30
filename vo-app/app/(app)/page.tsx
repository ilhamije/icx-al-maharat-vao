"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";
import { landingFor } from "@/lib/screens";

// "/" has no screen of its own. The Office is the home (it replaced the Overview, which moved to /overview); roles without it go to their first screen.
export default function Home() {
  const { me } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (me) router.replace(landingFor(me.capabilities));
  }, [me, router]);
  return null;
}
