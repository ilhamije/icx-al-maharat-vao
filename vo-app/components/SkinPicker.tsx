"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { SKINS, applySkin, currentSkin, type Skin } from "@/lib/theme";

// The three looks. The look changes at once; saving it on the account (users.theme) follows. If saving fails the look still applies on this device.
export function SkinPicker({ compact = false }: { compact?: boolean }) {
  const { t } = useI18n();
  const { me } = useAuth();
  const s = t.settings;
  const [skin, setSkin] = useState<Skin>(() => (typeof document === "undefined" ? "calm" : currentSkin()));
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);

  async function choose(next: Skin) {
    if (next === skin) return;
    setSkin(next);
    applySkin(next);
    setMsg(null);
    try {
      const r = await apiFetch("/me", { method: "PATCH", body: JSON.stringify({ theme: next }) });
      setMsg(r.ok ? { text: s.saved, ok: true } : { text: s.themeFailed, ok: false });
    } catch {
      setMsg({ text: s.themeFailed, ok: false });
    }
  }

  return (
    <>
      <div className={compact ? "office-seg" : "row"} role="group" aria-label={s.themeTitle} style={compact ? undefined : { flexWrap: "wrap" }}>
        {SKINS.map((k) => (
          <button key={k} type="button" className={compact ? undefined : "chip"} aria-pressed={skin === k} onClick={() => void choose(k)} disabled={!me}>
            {s.skin[k]}
          </button>
        ))}
      </div>
      {msg && !compact && <p className={msg.ok ? "ok small" : "error small"} role="status" style={{ marginBlockEnd: 0 }}>{msg.text}</p>}
      {msg && !msg.ok && compact && <span className="error small" role="status">{msg.text}</span>}
    </>
  );
}
