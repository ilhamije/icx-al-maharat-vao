"use client";

import { FindingsView } from "@/components/FindingsView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function AlertsPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_findings")) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.nav.alerts}</h1>
      <FindingsView mode="alerts" />
    </>
  );
}
