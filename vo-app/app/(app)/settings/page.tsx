"use client";

import { useState } from "react";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function SettingsPage() {
  const { t } = useI18n();
  const { signOut } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  async function changePassword(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const r = await apiFetch("/me/password", {
        method: "POST",
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      if (r.status === 204) {
        setMsg({ text: t.settings.changed, ok: true });
        // The server ended every session, so go back to the sign-in page.
        setTimeout(signOut, 1500);
        return;
      }
      setMsg({
        text: r.status === 400 ? t.settings.wrongCurrent : r.status === 422 ? t.settings.tooShort : t.settings.failed,
        ok: false,
      });
    } catch {
      setMsg({ text: t.settings.failed, ok: false });
    }
    setBusy(false);
  }

  return (
    <>
      <h1>{t.settings.title}</h1>
      <div className="card" style={{ marginBlockEnd: "1rem" }}>
        <h2>{t.language}</h2>
        <p className="muted">{t.settings.languageHelp}</p>
        <LanguageSwitcher />
      </div>
      <form className="card" onSubmit={changePassword} style={{ maxWidth: 480 }}>
        <h2>{t.settings.passwordTitle}</h2>
        <label className="field">
          <span>{t.settings.current}</span>
          <input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} dir="ltr" />
        </label>
        <label className="field">
          <span>{t.settings.next}</span>
          <input type="password" autoComplete="new-password" required minLength={12} value={next} onChange={(e) => setNext(e.target.value)} dir="ltr" />
        </label>
        {msg && (
          <p className={msg.ok ? "ok" : "error"} role="status">
            {msg.text}
          </p>
        )}
        <button className="btn" type="submit" disabled={busy}>
          {t.settings.change}
        </button>
      </form>
    </>
  );
}
