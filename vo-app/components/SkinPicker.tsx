"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { SKINS, applySkin, currentSkin, isSkin, type Skin } from "@/lib/theme";

// The look of the Dashboard, as a dropdown in the Dashboard toolbar. The look changes at once; saving it on the account (users.theme) follows.
// If saving fails the look still applies on this device.
export function SkinPicker() {
  const { t } = useI18n();
  const { me } = useAuth();
  const s = t.settings;
  const [skin, setSkin] = useState<Skin>(() => (typeof document === "undefined" ? "calm" : currentSkin()));
  const [failed, setFailed] = useState(false);

  async function choose(next: Skin) {
    if (next === skin) return;
    setSkin(next);
    applySkin(next);
    setFailed(false);
    try {
      const r = await apiFetch("/me", { method: "PATCH", body: JSON.stringify({ theme: next }) });
      if (!r.ok) setFailed(true);
    } catch {
      setFailed(true);
    }
  }

  return (
    <>
      <label className="inline-field office-skin">
        <span className="sr-only">{s.themeTitle}</span>
        <select value={skin} aria-label={s.themeTitle} disabled={!me} onChange={(e) => { if (isSkin(e.target.value)) void choose(e.target.value); }}>
          {SKINS.map((k) => <option key={k} value={k}>{s.themeTitle}: {s.skin[k]}</option>)}
        </select>
      </label>
      {failed && <span className="error small" role="status">{s.themeFailed}</span>}
    </>
  );
}
