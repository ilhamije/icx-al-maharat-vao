"use client";

import { Overview } from "@/components/Overview";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function OverviewPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_findings")) return <NoAccess />;
  return <Overview />;
}
