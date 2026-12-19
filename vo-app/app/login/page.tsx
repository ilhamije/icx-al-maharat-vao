"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { AgentMark } from "@/components/AgentMark";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { LoginOrbit, LoginWave } from "@/components/LoginVisual";
import { useAuth } from "@/lib/auth";
import { clientName } from "@/lib/client";
import { useI18n } from "@/lib/i18n/provider";
import { loginProblem, type LoginProblem } from "@/lib/loginError";

// Sign-in, in Diwan's look (2026-12-20): the office's mark lit in the middle with its five units around it, a wave of dots, what it does in
// three true lines, and the form on a card. On a phone the brand side becomes a
// slim band above the form. The password's Show button is a part of the field, not laid over it: laid over, it covered the dots in Arabic
// (the field is left to right, the button sat on its left; seen by Mr. Mohamed on 19 Dec).
export default function LoginPage() {
  const { t, lang } = useI18n();
  const { status, signIn } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [caps, setCaps] = useState(false);
  const [problem, setProblem] = useState<LoginProblem | null>(null);
  const [busy, setBusy] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const ids = useId();
  const client = clientName(lang);

  useEffect(() => {
    if (status === "authed") router.replace("/");
  }, [status, router]);
  useEffect(() => nameRef.current?.focus(), []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      await signIn(email.trim(), password);
      router.replace("/");
    } catch (err) {
      setProblem(loginProblem(err));
      setBusy(false);
    }
  }
  const capsCheck = (e: React.KeyboardEvent<HTMLInputElement>) => setCaps(e.getModifierState("CapsLock"));
  const message = problem === "invalid" ? t.login.invalid : problem === "tooMany" ? t.login.tooMany : problem === "server" ? t.login.server : problem ? t.login.network : null;
  const describe = [message ? `${ids}-error` : "", caps ? `${ids}-caps` : ""].filter(Boolean).join(" ") || undefined;

  return (
    <main className="login-split">
      <aside className="login-brand">
        <div className="login-mark">
          <AgentMark size={44} />
          <span>
            <strong className="login-brand-name">{t.appName}</strong>
            {client && <small className="login-client">{client}</small>}
          </span>
        </div>
        <div className="login-stage">
          <LoginOrbit />
        </div>
        <div className="login-brand-copy">
          <p className="login-tagline">{t.login.tagline}</p>
          <ul className="login-points">
            {t.login.points.map((p) => <li key={p}>{p}</li>)}
          </ul>
        </div>
        <LoginWave />
      </aside>
      <section className="login-panel">
        <div className="login-panel-top">
          <LanguageSwitcher />
        </div>
        <form className="login-form login-card" onSubmit={submit}>
          <h1>{t.login.title}</h1>
          <p className="muted">{client || t.login.subtitle}</p>
          <div className="field">
            <label htmlFor={`${ids}-name`}>{t.login.email}</label>
            {/* the full email or the part before the @ (vo-api app/logins.py): text, not email, so "naeem" is accepted */}
            <input id={`${ids}-name`} ref={nameRef} type="text" inputMode="email" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false}
              required value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" aria-describedby={`${ids}-hint`} />
            <small className="login-hint" id={`${ids}-hint`}>{t.login.usernameHint}</small>
          </div>
          <div className="field">
            <label htmlFor={`${ids}-pw`}>{t.login.password}</label>
            <div className="pw-field">
              <input id={`${ids}-pw`} type={show ? "text" : "password"} autoComplete="current-password" required value={password}
                onChange={(e) => setPassword(e.target.value)} onKeyUp={capsCheck} onKeyDown={capsCheck} onBlur={() => setCaps(false)} dir="ltr" aria-describedby={describe} />
              <button type="button" className="pw-toggle" aria-pressed={show} aria-controls={`${ids}-pw`} onClick={() => setShow((v) => !v)}>
                {show ? t.login.hidePassword : t.login.showPassword}
              </button>
            </div>
            {caps && <small className="login-caps" id={`${ids}-caps`}>{t.login.capsLock}</small>}
          </div>
          {message && (
            <div className="login-error" role="alert" id={`${ids}-error`}>
              <p>{message}</p>
              {problem === "invalid" && <p className="login-error-note">{t.login.lockNote}</p>}
            </div>
          )}
          <button className="btn login-submit" type="submit" disabled={busy} aria-busy={busy}>
            {busy ? t.login.submitting : t.login.submit}
          </button>
          <p className="login-forgot">{t.login.forgot}</p>
        </form>
      </section>
    </main>
  );
}
