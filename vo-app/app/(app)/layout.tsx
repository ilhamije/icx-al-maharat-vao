"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { ErrorPage } from "@/components/ErrorPage";
import { Shell } from "@/components/Shell";
import { ShellSkeleton } from "@/components/ShellSkeleton";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { status, retry } = useAuth();
  const { t } = useI18n();
  const router = useRouter();

  useEffect(() => {
    if (status === "anon") router.replace("/login");
  }, [status, router]);

  if (status === "offline") {
    return (
      <ErrorPage code="503" title={t.shell.offlineTitle} body={t.shell.offlineBody} embedded={false} actions={[{ label: t.shell.retry, onClick: retry, primary: true }]} />
    );
  }
  if (status !== "authed") return <ShellSkeleton />;
  return <Shell>{children}</Shell>;
}
