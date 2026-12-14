"use client";

import { InsightBoard } from "@/components/InsightBoard";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";

export default function BoardsPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return <InsightBoard />;
}
