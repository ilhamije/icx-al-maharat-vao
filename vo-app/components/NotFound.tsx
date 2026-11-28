"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { backTarget, screenByPath } from "@/lib/screens";

// A page that does not exist, or one the role may not open: a short message and a way back to the first useful screen.
export function NotFound() {
  const { t } = useI18n();
  const { me } = useAuth();
  const home = backTarget(me?.capabilities ?? []);
  const screen = screenByPath(home);
  return (
    <div className="card not-found">
      <h1>{t.notFound.title}</h1>
      <p className="muted">{t.notFound.body}</p>
      <Link className="btn" href={home}>{fill(t.notFound.backTo, { screen: screen ? t.nav[screen.key] : home })}</Link>
    </div>
  );
}
