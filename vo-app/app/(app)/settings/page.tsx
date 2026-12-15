"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { applyPalette, currentPalette, PALETTES, type Palette } from "@/lib/palette";
import { checkNewPassword } from "@/lib/password";
import { useI18n } from "@/lib/i18n/provider";

export default function SettingsPage() {
  const { t } = useI18n();
  const { signOut } = useAuth();
  const s = t.settings;
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [show, setShow] = useState(false);
  const [touched, setTouched] = useState({ next: false, confirm: false });
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [palette, setPalette] = useState<Palette>("full");
  useEffect(() => setPalette(currentPalette()), []);
  const choosePalette = (p: Palette) => {
    applyPalette(p);
    setPalette(p);
  };
  const problem = checkNewPassword(next, confirm);
  const nextError = touched.next && problem === "short" ? s.tooShort : null;
  const confirmError = touched.confirm && confirm !== "" && problem === "mismatch" ? s.mismatch : null;
  const ready = current !== "" && problem === "ok";

  async function changePassword(e: React.FormEvent) {
    e.preventDefault();
    setTouched({ next: true, confirm: true });
    if (!ready) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await apiFetch("/me/password", {
        method: "POST",
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      if (r.status === 204) {
        setMsg({ text: s.changed, ok: true });
        // The server ended every session, so go back to the sign-in page.
        setTimeout(signOut, 1500);
        return;
      }
      setMsg({ text: r.status === 400 ? s.wrongCurrent : r.status === 422 ? s.tooShort : s.failed, ok: false });
    } catch {
      setMsg({ text: s.failed, ok: false });
    }
    setBusy(false);
  }

  const type = show ? "text" : "password";
  return (
    <>
      <h1>{s.title}</h1>
      <section className="card colours" style={{ maxWidth: 480 }} role="radiogroup" aria-labelledby="colours-title" aria-describedby="colours-help">
        <h2 id="colours-title">{s.colours.title}</h2>
        <p id="colours-help" className="muted small">{s.colours.help}</p>
        {PALETTES.map((p) => (
          <label key={p} className="check colours-option">
            <input type="radio" name="palette" value={p} checked={palette === p} onChange={() => choosePalette(p)} />
            <span><b>{s.colours[p].label}</b><small className="muted">{s.colours[p].text}</small></span>
          </label>
        ))}
      </section>
      <form className="card" onSubmit={changePassword} style={{ maxWidth: 480 }} noValidate>
        <h2>{s.passwordTitle}</h2>
        <label className="field">
          <span>{s.current}</span>
          <input type={type} autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} dir="ltr" />
        </label>
        <label className="field">
          <span>{s.next}</span>
          <input type={type} autoComplete="new-password" required value={next} aria-invalid={!!nextError} aria-describedby="pw-rule"
            onChange={(e) => setNext(e.target.value)} onBlur={() => setTouched((x) => ({ ...x, next: true }))} dir="ltr" />
        </label>
        <p id="pw-rule" className={nextError ? "error small" : "muted small"}>{nextError ?? s.rule}</p>
        <label className="field">
          <span>{s.confirm}</span>
          <input type={type} autoComplete="new-password" required value={confirm} aria-invalid={!!confirmError}
            onChange={(e) => setConfirm(e.target.value)} onBlur={() => setTouched((x) => ({ ...x, confirm: true }))} dir="ltr" />
        </label>
        {confirmError && <p className="error small" role="alert">{confirmError}</p>}
        <label className="check">
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
          {s.show}
        </label>
        {msg && (
          <p className={msg.ok ? "ok" : "error"} role={msg.ok ? "status" : "alert"}>
            {msg.text}
          </p>
        )}
        <div className="row">
          <button className="btn" type="submit" disabled={busy || !ready}>
            {s.change}
          </button>
          {!ready && <span className="muted small">{s.fillAll}</span>}
        </div>
      </form>
    </>
  );
}
