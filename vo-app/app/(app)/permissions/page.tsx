"use client";

import { NoAccess } from "@/components/ErrorPage";
import { PermissionsView } from "@/components/PermissionsView";
import { useAuth } from "@/lib/auth";

export default function PermissionsPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_permissions")) return <NoAccess />;
  return <PermissionsView />;
}
