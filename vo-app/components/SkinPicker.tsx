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
      <label className="mode-pick" title={s.themeTitle}>
        <svg className="mode-icon" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 22a1 1 0 0 1 0-20 10 9 0 0 1 10 9 5 5 0 0 1-5 5h-2.25a1.75 1.75 0 0 0-1.4 2.8l.3.4a1.75 1.75 0 0 1-1.4 2.8z" />
          <circle cx="13.5" cy="6.5" r=".5" /><circle cx="17.5" cy="10.5" r=".5" /><circle cx="6.5" cy="12.5" r=".5" /><circle cx="8.5" cy="7.5" r=".5" />
        </svg>
        <select value={skin} aria-label={s.themeTitle} disabled={!me} onChange={(e) => { if (isSkin(e.target.value)) void choose(e.target.value); }}>
          {SKINS.map((k) => <option key={k} value={k}>{s.skin[k]}</option>)}
        </select>
      </label>
      {failed && <span className="error small" role="status">{s.themeFailed}</span>}
    </>
  );
}
