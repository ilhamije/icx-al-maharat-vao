"use client";

import { useParams } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { screenByPath, screensFor } from "@/lib/screens";

// Placeholder for every screen that is not built yet. It only shows for screens the role may open.
export default function ScreenPage() {
  const { screen } = useParams<{ screen: string }>();
  const { me } = useAuth();
  const { t } = useI18n();

  const def = screenByPath(`/${screen}`);
  const allowed = def && screensFor(me?.capabilities ?? []).some((s) => s.key === def.key);

  if (!def || !allowed) return <h1>{t.notFound.title}</h1>;
  return (
    <>
      <h1>{t.nav[def.key]}</h1>
      <div className="card">
        <h2>{t.comingSoon.title}</h2>
        <p className="muted">{t.comingSoon.body}</p>
      </div>
    </>
  );
}
