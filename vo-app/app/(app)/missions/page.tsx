"use client";

import { Suspense } from "react";
import { NoAccess } from "@/components/ErrorPage";
import { MissionsView } from "@/components/MissionsView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function MissionsPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_missions")) return <NoAccess />;
  return (
    <Suspense fallback={<p className="muted">{t.shell.loading}</p>}>
      <MissionsView />
    </Suspense>
  );
}
