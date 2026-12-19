"use client";

import { DecisionsView } from "@/components/DecisionsView";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";

export default function DecisionsPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_missions")) return <NoAccess />;
  return <DecisionsView />;
}
