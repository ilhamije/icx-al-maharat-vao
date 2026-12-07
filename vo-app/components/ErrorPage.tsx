"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { backTarget, screenByPath } from "@/lib/screens";

export type ErrorAction = { label: string; href?: string; onClick?: () => void; primary?: boolean };

// Every error screen looks and works the same: the status code, what happened in plain words, what to do next, and buttons that do it.
// `embedded` = inside the app shell (the menu stays); otherwise it fills the window (sign-in area, or when the app itself failed).
export function ErrorPage({ code, title, body, reference, actions, embedded = true }: {
  code: string;
  title: string;
  body: string;
  reference?: string | null;
  actions: ErrorAction[];
  embedded?: boolean;
}) {
  const { t } = useI18n();
  const card = (
    <section className="card error-page" role={code.startsWith("5") ? "alert" : undefined} aria-labelledby="err-title">
      <p className="error-code num" aria-hidden="true">{code}</p>
      <h1 id="err-title">{title}</h1>
      <p className="muted">{body}</p>
      {reference && <p className="muted small">{fill(t.errors.reference, { ref: reference })}</p>}
      <div className="row">
        {actions.map((a) =>
          a.href ? (
            <Link key={a.label} className={a.primary ? "btn" : "btn btn-quiet"} href={a.href}>{a.label}</Link>
          ) : (
            <button key={a.label} type="button" className={a.primary ? "btn" : "btn btn-quiet"} onClick={a.onClick}>{a.label}</button>
          ),
        )}
      </div>
    </section>
  );
  return embedded ? card : <div className="center-screen">{card}</div>;
}

// Where "go to ..." leads for the signed-in person: their first useful screen (a reviewer's own queue, else the first screen of the role).
export function useHomeAction(): ErrorAction {
  const { t } = useI18n();
  const { me } = useAuth();
  const home = backTarget(me?.capabilities ?? []);
  const screen = screenByPath(home);
  return { label: fill(t.notFound.backTo, { screen: screen ? t.nav[screen.key] : home }), href: home, primary: true };
}

// 403: a page the role may not open. Shown by every screen that checks a capability.
export function NoAccess() {
  const { t } = useI18n();
  const home = useHomeAction();
  return <ErrorPage code="403" title={t.errors.forbiddenTitle} body={t.errors.forbiddenBody} actions={[home]} />;
}

// 500: an unexpected error in a page. `reset` tries to draw the page again.
export function ServerError({ error, reset, embedded = true }: { error: Error & { digest?: string }; reset: () => void; embedded?: boolean }) {
  const { t } = useI18n();
  const home = useHomeAction();
  return (
    <ErrorPage
      code="500"
      title={t.errors.serverTitle}
      body={t.errors.serverBody}
      reference={error.digest ?? null}
      embedded={embedded}
      actions={[{ label: t.shell.retry, onClick: reset, primary: true }, { ...home, primary: false }]}
    />
  );
}
