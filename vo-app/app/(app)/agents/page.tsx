"use client";

import { AgentsList } from "@/components/AutomationLists";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function AgentsPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_automation")) return <NoAccess />;
  return <AgentsList />;
}
