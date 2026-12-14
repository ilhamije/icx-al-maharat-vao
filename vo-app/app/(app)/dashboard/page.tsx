"use client";

import { OfficeView } from "@/components/OfficeView";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

// The Dashboard: the Office of the scope of work (S01). It was /office, which now redirects here. The greeting is the visible head of the page;
// the page title stays for screen readers.
export default function DashboardPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return (
    <>
      <h1 className="sr-only">{t.nav.dashboard}</h1>
      <OfficeView />
    </>
  );
}
