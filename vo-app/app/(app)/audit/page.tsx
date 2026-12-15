"use client";

import { AuditView } from "@/components/AuditView";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";

export default function AuditPage() {
  const { me } = useAuth();
  const caps = me?.capabilities ?? [];
  if (!caps.includes("read_audit_log") && !caps.includes("read_audit_summary")) return <NoAccess />;
  return <AuditView />;
}
