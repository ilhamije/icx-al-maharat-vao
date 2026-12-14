"use client";

import { ControlTower } from "@/components/ControlTower";
import { NoAccess } from "@/components/ErrorPage";
import { useAuth } from "@/lib/auth";

export default function ControlPage() {
  const { me } = useAuth();
  if (!me?.capabilities.includes("view_control")) return <NoAccess />;
  return <ControlTower />;
}
