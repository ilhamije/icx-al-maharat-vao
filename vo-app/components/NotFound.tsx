"use client";

import { ErrorPage, useHomeAction } from "@/components/ErrorPage";
import { useI18n } from "@/lib/i18n/provider";

// 404: an address that leads to no page. A short message and a way back to the first useful screen.
export function NotFound() {
  const { t } = useI18n();
  const home = useHomeAction();
  return <ErrorPage code="404" title={t.notFound.title} body={t.notFound.body} actions={[home]} />;
}
