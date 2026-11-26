"use client";

import { FindingsView } from "@/components/FindingsView";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function ReviewPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  if (!me?.capabilities.includes("decide_findings")) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.nav.review}</h1>
      <FindingsView mode="review" />
    </>
  );
}
