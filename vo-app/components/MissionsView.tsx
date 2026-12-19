"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Icon } from "@/components/Icon";
import { MissionDrawer } from "@/components/MissionDrawer";
import { MissionForm } from "@/components/MissionForm";
import { Nums } from "@/components/Nums";
import { Reminders } from "@/components/Reminders";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { COLUMNS, MISSIONS_EVENT, NO_FILTERS, byPerson, filterMissions, filtering, isClosed, isLate, missionNo, moveNeeds, reopensRoutine, tally, wingOf, type Board, type Filters, type Mission, type MissionStatus, type Reminder } from "@/lib/missions";
import { ROOMS } from "@/lib/officeRooms";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";

const POLL_MS = 30_000;

// The mission board (the scope's S05, drawn as the Diwan handoff's S04): six columns, a card dragged from one to the next or moved from its
// drawer (keyboard and phone), the same missions as a list or by person (each owner's missions), and the person's own reminders under it.
export function MissionsView() {
  const { t, lang } = useI18n();
  const m = t.missions;
  const { me } = useAuth();
  const canWork = me?.capabilities.includes("work_missions") ?? false;
  const router = useRouter();
  const pathname = usePathname();
  const raw = Number(useSearchParams().get("m"));
  const openId = Number.isInteger(raw) && raw > 0 ? raw : null; // in the address, so a link opens the mission and the back button closes it
  const [board, setBoard] = useState<Board | null>(null);
  const [reminders, setReminders] = useState<Reminder[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [view, setView] = useState<"board" | "list" | "person">("board");
  const [f, setF] = useState<Filters>(NO_FILTERS);
  const [creating, setCreating] = useState(false);
  const [moveTo, setMoveTo] = useState<MissionStatus | null>(null);
  const [dragging, setDragging] = useState<Mission | null>(null);
  const [over, setOver] = useState<MissionStatus | null>(null);
  const [moveError, setMoveError] = useState<string | null>(null);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const [b, r] = await Promise.all([apiFetch("/missions"), apiFetch("/reminders")]);
      if (!b.ok || !r.ok) throw new Error(`${b.status} ${r.status}`);
      setBoard((await b.json()) as Board);
      setReminders((await r.json()) as Reminder[]);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);
  usePolling(load, POLL_MS);
  // a mission or a reminder confirmed in the chat pane beside the board (2026-12-18) shows at once, not at the next poll
  useEffect(() => {
    const on = () => void load();
    window.addEventListener(MISSIONS_EVENT, on);
    return () => window.removeEventListener(MISSIONS_EVENT, on);
  }, [load]);

  const open = (id: number | null, to: MissionStatus | null = null) => {
    setMoveTo(to);
    router.push(id === null ? pathname : `${pathname}?m=${id}`, { scroll: false });
  };

  async function drop(to: MissionStatus) {
    const x = dragging;
    setDragging(null);
    setOver(null);
    if (!x || x.status === to) return;
    setMoveError(null);
    if (moveNeeds(to)) return open(x.id, to); // Done asks for its evidence first
    // shown in its new column at once; the next read corrects it if the server refused
    setBoard((b) => (b ? { ...b, items: b.items.map((i) => (i.id === x.id ? { ...i, status: to } : i)) } : b));
    try {
      const r = await apiFetch(`/missions/${x.id}/move`, { method: "POST", body: JSON.stringify({ from_status: x.status, to_status: to }) });
      if (!r.ok) setMoveError(r.status === 409 ? (reopensRoutine(x, to) ? m.reopenConflict : m.conflict) : m.saveFailed);
    } catch {
      setMoveError(m.saveFailed);
    }
    await load();
  }

  if (!board) return failed ? <p className="error" role="alert">{m.loadFailed}</p> : <p className="muted">{t.shell.loading}</p>;

  const shown = filterMissions(board.items, f);
  const n = tally(board.items);
  const roomName = (d: string) => (t.office.rooms.list as Record<string, { name: string } | undefined>)[d]?.name ?? d;

  const meta = (x: Mission, withOwner = true) => (
    <>
      {!withOwner ? null : x.owner ? <span className="ms-owner"><i aria-hidden="true">{x.owner.name.trim().charAt(0)}</i>{x.owner.name}</span> : <span className="ms-owner muted">{m.noOwner}</span>}
      {x.due_at && !isClosed(x.status) && (
        <span className={isLate(x.clock) ? "ms-due ms-late" : x.clock === "half" ? "ms-due ms-half" : "ms-due"} title={formatDateTime(x.due_at, lang)}>
          <Icon name="clock" size={14} />
          {isLate(x.clock) && <>{m.clock[x.clock as "overdue" | "escalated"]} · </>}{formatRelative(x.due_at, lang)}
        </span>
      )}
      {x.closed_at && <span className="ms-due" title={formatDateTime(x.closed_at, lang)}>{formatRelative(x.closed_at, lang)}</span>}
    </>
  );

  const card = (x: Mission) => (
    <li
      key={x.id}
      draggable={canWork}
      data-dragging={dragging?.id === x.id ? "true" : undefined}
      onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", missionNo(x.id)); setDragging(x); }}
      onDragEnd={() => { setDragging(null); setOver(null); }}
    >
      <button type="button" className={`ms-card ms-${wingOf(x.department)}`} onClick={() => open(x.id)}>
        <span className="ms-top"><span>{roomName(x.department)}</span><bdi dir="ltr" className="num">{missionNo(x.id)}</bdi></span>
        <strong dir="auto">{x.title}</strong>
        {x.blocked_reason && <span className="pill sev-high">{m.blocked}</span>}
        <span className="ms-meta">{meta(x)}</span>
        {x.reference && <bdi className="ms-ref">{x.reference}</bdi>}
      </button>
    </li>
  );

  const row = (x: Mission, withOwner = true) => (
    <li key={x.id}>
      <button type="button" className="ms-row" onClick={() => open(x.id)}>
        <bdi dir="ltr" className="num muted">{missionNo(x.id)}</bdi>
        <span className="finding-main"><strong dir="auto">{x.title}</strong><small>{roomName(x.department)}{x.reference && <> · <bdi>{x.reference}</bdi></>}</small></span>
        <span className="row"><span className="pill sev-low">{m.status[x.status]}</span>{x.blocked_reason && <span className="pill sev-high">{m.blocked}</span>}</span>
        <span className="ms-meta">{meta(x, withOwner)}</span>
      </button>
    </li>
  );

  const { groups, idle } = byPerson(shown, board.people);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{m.title}</h1>
          <p className="muted ms-sub">{m.sub}</p>
        </div>
        {canWork && <button type="button" className="btn" onClick={() => setCreating(true)}>{m.newButton}</button>}
      </div>

      <ul className="ms-tally">
        {(["open", "waiting", "blocked", "late"] as const).map((k) => <li key={k} data-bad={(k === "late" || k === "blocked") && n[k] > 0 ? "true" : undefined}><b className="num">{n[k]}</b><span>{m.tally[k]}</span></li>)}
      </ul>

      <div className="filters ms-filters">
        <div className="chips" role="group" aria-label={m.viewLabel}>
          {(["board", "list", "person"] as const).map((v) => <button key={v} type="button" className="chip" aria-pressed={view === v} onClick={() => setView(v)}>{m.views[v]}</button>)}
          <button type="button" className="chip" aria-pressed={f.late} onClick={() => setF({ ...f, late: !f.late })}>{m.lateOnly}</button>
        </div>
        <label className="field grow"><span className="sr-only">{m.search}</span><input type="search" value={f.q} placeholder={m.search} maxLength={200} onChange={(e) => setF({ ...f, q: e.target.value })} /></label>
        <label className="inline-field"><span>{m.form.department}</span>
          <select value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
            <option value="">{m.all}</option>
            {ROOMS.map((r) => <option key={r.id} value={r.id}>{roomName(r.id)}</option>)}
          </select>
        </label>
        <label className="inline-field"><span>{m.form.owner}</span>
          <select value={f.owner} onChange={(e) => setF({ ...f, owner: e.target.value })}>
            <option value="">{m.everyone}</option>
            {canWork && me && <option value={me.id}>{m.mine}</option>}
            <option value="none">{m.noOwner}</option>
            {board.people.filter((p) => p.id !== me?.id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      </div>

      {failed && <p className="error" role="alert">{m.loadFailed}</p>}
      {moveError && <p className="error" role="alert">{moveError}</p>}
      {board.truncated && <p className="muted small">{fill(m.truncated, { n: board.items.length })}</p>}

      {board.items.length === 0 ? (
        <div className="empty"><p>{canWork ? m.empty : m.emptyReader}</p></div>
      ) : shown.length === 0 ? (
        <div className="empty"><p>{m.noMatch}</p>{filtering(f) && <button type="button" className="btn btn-quiet" onClick={() => setF(NO_FILTERS)}>{m.clear}</button>}</div>
      ) : view === "board" ? (
        <div className="ms-scroll" tabIndex={0} role="region" aria-label={m.title}>
          <div className="ms-board">
            {COLUMNS.map((s) => {
              const col = shown.filter((x) => x.status === s);
              return (
                <section
                  key={s}
                  className={`ms-col ms-col-${s}`}
                  aria-labelledby={`ms-col-${s}`}
                  data-over={over === s ? "true" : undefined}
                  data-empty={col.length === 0 ? "true" : undefined}
                  onDragOver={(e) => { if (dragging) { e.preventDefault(); if (over !== s) setOver(s); } }}
                  onDrop={(e) => { e.preventDefault(); void drop(s); }}
                >
                  <h2 id={`ms-col-${s}`}><i aria-hidden="true" />{m.status[s]}<span className="num">{col.length}</span></h2>
                  <ul>{col.map(card)}</ul>
                </section>
              );
            })}
          </div>
        </div>
      ) : view === "person" ? (
        <div className="ms-people" role="region" aria-label={m.person.label}>
          {groups.map((g) => {
            const key = g.person?.id ?? "none";
            return (
              <section key={key} className="ms-person" aria-labelledby={`ms-p-${key}`}>
                <header className="ms-person-head">
                  <h2>
                    {g.person ? (
                      <span className="ms-owner"><i aria-hidden="true">{g.person.name.trim().charAt(0)}</i><bdi id={`ms-p-${key}`}>{g.person.name}</bdi>{g.person.id === me?.id && <small>({m.person.you})</small>}</span>
                    ) : <span id={`ms-p-${key}`} className="ms-owner muted">{m.noOwner}</span>}
                  </h2>
                  <ul className="ms-person-tally">
                    <li><b className="num">{g.open.length}</b><span>{m.tally.open}</span></li>
                    {(["late", "waiting", "blocked"] as const).filter((k) => g[k] > 0).map((k) => (
                      <li key={k} data-bad={k !== "waiting" ? "true" : undefined}><b className="num">{g[k]}</b><span>{m.tally[k]}</span></li>
                    ))}
                  </ul>
                </header>
                {g.open.length > 0 ? <ul className="finding-rows ms-list">{g.open.map((x) => row(x, false))}</ul> : <p className="muted small">{m.person.nothingOpen}</p>}
                {g.closed.length > 0 && (
                  <details className="ms-person-closed">
                    <summary>{countText(m.person.closed, g.closed.length, lang, { d: board.closed_days })}</summary>
                    <ul className="finding-rows ms-list">{g.closed.map((x) => row(x, false))}</ul>
                  </details>
                )}
              </section>
            );
          })}
          {/* who has nothing open, so a manager sees who is free; only without filters, where it is the whole truth */}
          {!filtering(f) && idle.length > 0 && (
            <p className="muted small ms-idle">{m.person.idle} {new Intl.ListFormat(lang, { type: "conjunction" }).format(idle.map((p) => (p.id === me?.id ? `${p.name} (${m.person.you})` : p.name)))}</p>
          )}
        </div>
      ) : (
        <ul className="finding-rows ms-list">{shown.map((x) => row(x))}</ul>
      )}
      <p className="muted small"><Nums text={fill(m.closedNote, { n: board.closed_days })} /></p>

      {reminders && <Reminders items={reminders} onChanged={() => void load()} onOpenMission={(id) => open(id)} />}

      {creating && <MissionForm people={board.people} onClose={() => setCreating(false)} onSaved={(x) => { setCreating(false); void load(); open(x.id); }} />}
      {openId !== null && <MissionDrawer key={openId} id={openId} moveTo={moveTo} people={board.people} canWork={canWork} onClose={() => open(null)} onChanged={() => void load()} />}
    </>
  );
}
