"use client";

import { useEffect, useState } from "react";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { UNREAD_EVENT, call } from "@/lib/messenger";

type State = { enabled: boolean; by: string | null; at: string | null };

// The messenger's off switch, on the Admin page, for the ICX admin only (capability switch_messenger). Off = nobody reads or writes; nothing is deleted.
export function MessengerSwitch() {
  const { t, lang } = useI18n();
  const s = t.messenger.switch;
  const [state, setState] = useState<State | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    call<State>("/switch").then(setState).catch(() => setFailed(true));
  }, []);

  async function turn(enabled: boolean) {
    setBusy(true);
    setFailed(false);
    try {
      setState(await call<State>("/switch", "POST", { enabled }));
      setAsking(false);
      window.dispatchEvent(new Event(UNREAD_EVENT)); // the menu shows or hides it at once
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  return (
    <section className="card mg-switch" aria-labelledby="mg-switch-title">
      <h2 id="mg-switch-title">{s.title}</h2>
      {state && (
        <p role="status" className={state.enabled ? "ok" : "error"}>
          {state.enabled ? s.on : fill(s.off, { time: state.at ? formatDateTime(state.at, lang) : "-", name: state.by ?? "-" })}
        </p>
      )}
      <p className="muted small">{s.help}</p>
      {failed && <p className="error" role="alert">{s.failed}</p>}
      {state && !state.enabled && <button type="button" className="btn" disabled={busy} onClick={() => void turn(true)}>{s.turnOn}</button>}
      {state?.enabled && !asking && <button type="button" className="btn btn-danger" onClick={() => setAsking(true)}>{s.turnOff}</button>}
      {state?.enabled && asking && (
        <div className="row" role="alertdialog" aria-label={s.ask}>
          <b>{s.ask}</b>
          <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void turn(false)}>{s.yes}</button>
          <button type="button" className="btn btn-quiet" autoFocus onClick={() => setAsking(false)}>{t.messenger.cancel}</button>
        </div>
      )}
    </section>
  );
}
