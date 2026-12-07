"use client";

import { Suspense } from "react";
import { FindingsView } from "@/components/FindingsView";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function ReviewPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("decide_findings")) return <NoAccess />;
  return (
    <>
      <h1>{t.nav.review}</h1>
      <p className="muted">{t.findings.queueSubtitle}</p>
      <Suspense fallback={<p className="muted">{t.shell.loading}</p>}>
        <FindingsView mode="review" />
      </Suspense>
    </>
  );
}
