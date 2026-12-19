"use client";

import { Suspense } from "react";
import { NoAccess } from "@/components/ErrorPage";
import { InvoicesView } from "@/components/InvoicesView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

// The same people as Accounting & collections (plans/invoices-design.md, 2026-12-18).
export default function InvoicesPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return (
    <Suspense fallback={<p className="muted">{t.shell.loading}</p>}>
      <InvoicesView />
    </Suspense>
  );
}
