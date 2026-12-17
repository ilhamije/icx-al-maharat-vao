"use client";

import { Suspense } from "react";
import { NoAccess } from "@/components/ErrorPage";
import { MessengerView } from "@/components/MessengerView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function MessengerPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("use_messenger")) return <NoAccess />;
  return (
    <Suspense fallback={<p className="muted">{t.shell.loading}</p>}>
      <MessengerView me={me} />
    </Suspense>
  );
}
