"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { clientName } from "@/lib/client";
import { useI18n } from "@/lib/i18n/provider";

// Sign-in: a brand panel (the sidebar's Deep Sapphire) beside the form; on a phone the panel becomes a slim band above it. The saved Mode (Calm,
// Cyberpunk, Pixel) is for the Dashboard only, so this page is always Calm.
export default function LoginPage() {
  const { t, lang } = useI18n();
  const { status, signIn } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const client = clientName(lang);

  useEffect(() => {
    if (status === "authed") router.replace("/");
  }, [status, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password);
      router.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? t.login.invalid : t.login.network);
      setBusy(false);
    }
  }

  return (
    <main className="login-split">
      <aside className="login-brand">
        <strong className="login-brand-name">{t.appName}</strong>
        <div className="login-brand-copy">
          <p className="login-tagline">{t.login.tagline}</p>
          {client && <p className="login-client">{client}</p>}
        </div>
      </aside>
      <section className="login-panel">
        <div className="login-panel-top">
          <LanguageSwitcher />
        </div>
        <form className="login-form" onSubmit={submit} noValidate={false}>
          <h1>{t.login.title}</h1>
          <p className="muted">{client || t.login.subtitle}</p>
          <label className="field">
            <span>{t.login.email}</span>
            {/* the full email or the part before the @ (vo-api app/logins.py): text, not email, so "naeem" is accepted */}
            <input type="text" inputMode="email" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} required
              value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" />
          </label>
          <label className="field">
            <span>{t.login.password}</span>
            <span className="pw-wrap">
              <input type={show ? "text" : "password"} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr"
                aria-describedby={error ? "login-error" : undefined} />
              <button type="button" className="pw-toggle" aria-pressed={show} onClick={() => setShow((v) => !v)}>
                {show ? t.login.hidePassword : t.login.showPassword}
              </button>
            </span>
          </label>
          {error && (
            <p className="error" role="alert" id="login-error">
              {error}
            </p>
          )}
          <button className="btn login-submit" type="submit" disabled={busy}>
            {busy ? t.login.submitting : t.login.submit}
          </button>
        </form>
      </section>
    </main>
  );
}
