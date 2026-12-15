"use client";

import Link from "next/link";
import { useState } from "react";
import { MissionForm } from "@/components/MissionForm";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { missionNo, type MissionDraft } from "@/lib/missions";

// "Make this a mission": under a chat answer and on a finding. Nothing is made until the person saves the form.
export function MakeMission({ draft }: { draft: MissionDraft }) {
  const { t } = useI18n();
  const { me } = useAuth();
  const [open, setOpen] = useState(false);
  const [made, setMade] = useState<number | null>(null);
  if (!me?.capabilities.includes("work_missions")) return null;
  return (
    <div className="row ms-make">
      <button type="button" className="btn btn-quiet" onClick={() => setOpen(true)}>{t.missions.make}</button>
      {made !== null && <span role="status" className="small">{t.missions.made} <Link className="link" href={`/missions?m=${made}`}><bdi dir="ltr">{missionNo(made)}</bdi></Link></span>}
      {open && <MissionForm draft={draft} onClose={() => setOpen(false)} onSaved={(m) => { setMade(m.id); setOpen(false); }} />}
    </div>
  );
}
