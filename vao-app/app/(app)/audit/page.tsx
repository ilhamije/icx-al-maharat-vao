"use client";

import { AuditView } from "@/components/AuditView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function AuditPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  const caps = me?.capabilities ?? [];
  if (!caps.includes("read_audit_log") && !caps.includes("read_audit_summary")) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.nav.audit}</h1>
      <AuditView />
    </>
  );
}
