"use client";

import { NoAccess } from "@/components/ErrorPage";
import { ExecutiveView } from "@/components/ExecutiveView";
import { useAuth } from "@/lib/auth";

export default function ExecutivePage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return <ExecutiveView />;
}
