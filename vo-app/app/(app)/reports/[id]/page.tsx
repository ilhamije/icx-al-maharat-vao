"use client";

import { useParams } from "next/navigation";
import { DeliveredReport } from "@/components/DeliveredReport";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";
import { inboxId } from "@/lib/schedules";

// One delivered report by its id. An address that is not an id shows the page's own "not found" (no request is sent).
export default function DeliveredReportPage() {
  const { me } = useAuth();
  const params = useParams<{ id: string }>();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return <DeliveredReport key={params.id} id={inboxId(params.id)} />;
}
