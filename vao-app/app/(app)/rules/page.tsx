"use client";

import { RulesView } from "@/components/RulesView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function RulesPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("change_rules")) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.nav.rules}</h1>
      <RulesView />
    </>
  );
}
