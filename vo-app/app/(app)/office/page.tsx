"use client";

import { OfficeView } from "@/components/OfficeView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function OfficePage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.nav.office}</h1>
      <OfficeView />
    </>
  );
}
