"use client";

import { Suspense } from "react";
import { NoAccess } from "@/components/ErrorPage";
import { StatementView } from "@/components/StatementView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

// The statement of account: a static segment, so Next.js serves it before the invoice page's [id].
export default function StatementPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return (
    <Suspense fallback={<p className="muted">{t.shell.loading}</p>}>
      <StatementView />
    </Suspense>
  );
}
