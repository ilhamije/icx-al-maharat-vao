"use client";

import { useParams } from "next/navigation";
import { NoAccess } from "@/components/ErrorPage";
import { InvoiceView } from "@/components/InvoiceView";
import { useAuth } from "@/lib/auth";
import { positiveId } from "@/lib/invoices";

// One invoice or bill by its Odoo id. An address that is not a whole number shows the page's own "not found" (no request is sent).
export default function InvoicePage() {
  const { me } = useAuth();
  const params = useParams<{ id: string }>();
  if (!me?.capabilities.includes("view_dashboards")) return <NoAccess />;
  return <InvoiceView id={positiveId(params.id)} />;
}
