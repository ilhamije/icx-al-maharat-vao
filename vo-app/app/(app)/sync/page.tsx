"use client";

import { SyncView } from "@/components/SyncView";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";

export default function SyncPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("manage_users")) return <NoAccess />;
  return <SyncView />;
}
