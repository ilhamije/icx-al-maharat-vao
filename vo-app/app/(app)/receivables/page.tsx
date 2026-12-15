"use client";

import { NoAccess } from "@/components/ErrorPage";
import { ReceivablesView } from "@/components/ReceivablesView";
import { useAuth } from "@/lib/auth";

export default function ReceivablesPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return <ReceivablesView />;
}
