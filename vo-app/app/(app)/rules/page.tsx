"use client";

import { NoAccess } from "@/components/ErrorPage";
import { RulesView } from "@/components/RulesView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function RulesPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  const caps = me?.capabilities ?? [];
  if (!caps.includes("view_rules") && !caps.includes("change_rules")) return <NoAccess />;
  return (
    <>
      <h1>{t.nav.rules}</h1>
      <RulesView />
    </>
  );
}
