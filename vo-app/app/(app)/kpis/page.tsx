"use client";

import { NoAccess } from "@/components/ErrorPage";
import { KpiBoard } from "@/components/KpiBoard";
import { useAuth } from "@/lib/auth";

export default function KpisPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_control")) return <NoAccess />;
  return <KpiBoard />;
}
