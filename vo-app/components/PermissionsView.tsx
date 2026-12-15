"use client";

import { useCallback, useEffect, useState } from "react";
import { Icon } from "@/components/Icon";
import { NavIcon } from "@/components/NavIcon";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { isKnownCapability, isRoleKey, LEVEL, type Level, permissionRows, type Permissions, screensOfRole } from "@/lib/permissions";
import { countText } from "@/lib/plural";
import { groupOf, MENU_GROUPS } from "@/lib/screens";

const LEVELS: Level[] = ["see", "act", "approve"];

// Permissions (the design handoff's S21): who may see and do what. The table comes from GET /permissions, which reads the same table the API
// checks on every request, so the page cannot show a right the office does not enforce. Read-only on purpose: the handoff's editable cells
// would make permissions a setting, and here they are code. Pick a role to mark its column and to list the screens it opens.
export function PermissionsView() {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const p = t.permissions;
  const [data, setData] = useState<Permissions | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/permissions");
      if (!res.ok) {
        setFailed(true);
        return;
      }
      setData((await res.json()) as Permissions);
      setFailed(false);
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const refresh = <button type="button" className="btn btn-quiet" disabled={loading} onClick={() => void load()}>{t.overview.money.refresh}</button>;
  const head = (
    <header className="ib-head">
      <div className="ib-head-text">
        <h1 className="ib-title">{p.title}</h1>
        <p className="ib-sub">{p.sub}</p>
      </div>
      {refresh}
    </header>
  );

  if (!data) {
    return (
      <div className="ib">
        {head}
        {failed ? <p className="error" role="alert">{p.failed}</p> : <p className="muted" role="status">{p.loading}</p>}
      </div>
    );
  }

  const roleName = (r: string) => (isRoleKey(r) ? t.roles[r] : r);
  const capName = (c: string) => (isKnownCapability(c) ? p.caps[c] : c);
  const levelOf = (c: string): Level => (isKnownCapability(c) ? LEVEL[c] : "see");
  const mine = me && data.roles.some((r) => r.role === me.role) ? me.role : null;
  const selected = picked ?? mine ?? data.roles[0]?.role ?? null;
  const rows = permissionRows(data.capabilities);
  const screens = selected ? screensOfRole(data, selected) : [];
  const cols = data.roles.length + 1;
  const mark = (role: string) => (role === selected ? " pm-picked" : "");

  return (
    <div className="ib pm">
      {head}
      {failed && <p className="error" role="alert">{p.failed}</p>}

      <section className="card ib-card" aria-label={p.title} aria-busy={loading}>
        <div className="pm-legend" aria-label={p.legend.title}>
          {LEVELS.map((l) => <span key={l}><span className={`pm-on pm-${l}`} aria-hidden="true">✓</span> {p.legend[l]}</span>)}
          <span><span className="pm-off" aria-hidden="true">–</span> {p.legend.no}</span>
        </div>
        <div className="pm-scroll">
          <table className="rc-table pm-table">
            <caption className="sr-only">{p.title}</caption>
            <thead>
              <tr>
                <th scope="col">{p.capability}</th>
                {data.roles.map((r) => (
                  <th key={r.role} scope="col" className={`pm-col${mark(r.role)}`}>
                    <span className="pm-role">{roleName(r.role)}</span>
                    <span className="pm-people">{countText(p.people, r.people, lang)}</span>
                    {r.role === mine && <span className="pm-you">{p.you}</span>}
                  </th>
                ))}
              </tr>
            </thead>
            {rows.map((g) => (
              <tbody key={g.key}>
                <tr className="pm-group">
                  <th scope="rowgroup" colSpan={cols}>{p.groups[g.key]}</th>
                </tr>
                {g.caps.map((c) => {
                  const level = levelOf(c);
                  return (
                    <tr key={c}>
                      <th scope="row">
                        <span>{capName(c)}</span> <span className={`pm-level pm-${level}`}>{p.legend[level]}</span>
                      </th>
                      {data.roles.map((r) => {
                        const on = r.capabilities.includes(c);
                        return (
                          <td key={r.role} className={`pm-cell${mark(r.role)}`}>
                            {on ? <span className={`pm-on pm-${level}`} aria-hidden="true">✓</span> : <span className="pm-off" aria-hidden="true">–</span>}
                            <span className="sr-only">{on ? p.yes : p.no}</span>
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            ))}
          </table>
        </div>
        <p className="ib-lock pm-fixed"><Icon name="lock" size={14} /> {p.fixed}</p>
      </section>

      <div className="pm-grid">
        <section className="card ib-card" aria-labelledby="pm-preview">
          <div className="ib-rowh">
            <h2 id="pm-preview">{p.preview.title}</h2>
            <div className="seg" role="group" aria-label={p.preview.pick}>
              {data.roles.map((r) => (
                <button key={r.role} type="button" aria-pressed={selected === r.role} onClick={() => setPicked(r.role)}>{roleName(r.role)}</button>
              ))}
            </div>
          </div>
          {screens.length === 0 ? <p className="muted">{p.preview.none}</p> : (
            <div className="pm-screens">
              {MENU_GROUPS.map((g) => {
                const list = screens.filter((s) => groupOf(s.key) === g);
                if (list.length === 0) return null;
                const label = g === "work" ? t.shell.groupWork : g === "automation" ? t.shell.groupAutomation : t.shell.groupAdmin;
                return (
                  <div key={g}>
                    <h3 className="pm-screens-h">{label}</h3>
                    <ul>
                      {list.map((s) => <li key={s.key}><NavIcon name={s.key} /> <span>{t.nav[s.key]}</span></li>)}
                    </ul>
                  </div>
                );
              })}
            </div>
          )}
          <p className="muted pm-note">{p.preview.note}</p>
        </section>

        <section className="card ib-card" aria-labelledby="pm-missing">
          <div className="ib-rowh">
            <h2 id="pm-missing">{p.missing.title}</h2>
          </div>
          <ul className="rc-missing">
            <li><Icon name="lock" size={14} /> <span>{p.missing.matrix}</span></li>
            <li><Icon name="lock" size={14} /> <span>{p.missing.exceptions}</span></li>
          </ul>
        </section>
      </div>
    </div>
  );
}
