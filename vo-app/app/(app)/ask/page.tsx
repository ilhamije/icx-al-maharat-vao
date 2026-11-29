"use client";

import { AskView } from "@/components/AskView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function AskPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_dashboards")) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.ask.title}</h1>
      <AskView />
    </>
  );
}
