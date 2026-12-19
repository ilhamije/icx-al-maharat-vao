"use client";

import { Suspense } from "react";
import { NoAccess } from "@/components/ErrorPage";
import { ReportsView } from "@/components/ReportsView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

// Reports > Routines: a static segment, so Next.js serves it before a delivered report's [id]. Only for the people who may set routines up
// (manage_routines: management and the ICX admin); approving them needs approve_routines on top (management).
export default function RoutinesPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  const caps = me?.capabilities ?? [];
  if (!caps.includes("view_dashboards") || !caps.includes("manage_routines")) return <NoAccess />;
  return (
    <Suspense fallback={<p className="muted">{t.shell.loading}</p>}>
      <ReportsView tab="routines" />
    </Suspense>
  );
}
