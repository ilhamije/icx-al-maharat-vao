"use client";

import { SyncView } from "@/components/SyncView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function SyncPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("manage_users")) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.nav.sync}</h1>
      <SyncView />
    </>
  );
}
