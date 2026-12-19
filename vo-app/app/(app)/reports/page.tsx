"use client";

import { NoAccess } from "@/components/ErrorPage";
import { ReportsView } from "@/components/ReportsView";
import { useAuth } from "@/lib/auth";

// Reports > Delivered: everybody who sees the figures has an inbox of the reports routines left for them (plans/routines-design.md, 2026-12-18).
export default function ReportsPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return <ReportsView tab="delivered" />;
}
