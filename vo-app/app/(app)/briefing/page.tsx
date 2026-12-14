"use client";

import { Briefing } from "@/components/Briefing";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";

export default function BriefingPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return <Briefing />;
}
