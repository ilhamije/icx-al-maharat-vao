"use client";

import { Suspense } from "react";
import { FindingsView } from "@/components/FindingsView";
import { NotFound } from "@/components/NotFound";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function AlertsPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_findings")) return <NotFound />;
  return (
    <>
      <h1>{t.nav.alerts}</h1>
      <p className="muted">{t.findings.allSubtitle}</p>
      <Suspense fallback={<p className="muted">{t.shell.loading}</p>}>
        <FindingsView mode="alerts" />
      </Suspense>
    </>
  );
}
