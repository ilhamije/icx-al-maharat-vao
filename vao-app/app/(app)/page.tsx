"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";
import { homeFor } from "@/lib/screens";

export default function Home() {
  const { me } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (me) router.replace(homeFor(me.capabilities));
  }, [me, router]);
  return null;
}
