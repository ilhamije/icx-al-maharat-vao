"use client";

import { OfficeView } from "@/components/OfficeView";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

// The Dashboard: the animated office (floor, list, the sample office on a demo instance). It was /office, which now redirects here.
export default function DashboardPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return (
    <>
      <h1>{t.nav.dashboard}</h1>
      <OfficeView />
    </>
  );
}
