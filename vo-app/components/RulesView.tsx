"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fill, pick } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { areaOfRule, bands, checkThresholds, onCount, ruleMatches, rulesByArea, type RulesData } from "@/lib/rules";

export function RulesView() {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const r = t.rules;
  // Reading is for reviewers and auditors, changing is for admins (the API enforces the same; this only tells the user).
  const canChange = !!me?.capabilities.includes("change_rules");
  const [query, setQuery] = useState("");
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  const [data, setData] = useState<RulesData | null>(null);
  const [failed, setFailed] = useState(false);
  const [high, setHigh] = useState("");
  const [medium, setMedium] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const accept = useCallback((d: RulesData) => {
    setData(d);
    setHigh(String(d.thresholds.high_min));
    setMedium(String(d.thresholds.medium_min));
  }, []);

  useEffect(() => {
    let live = true;
    apiFetch("/rules")
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        return (await res.json()) as RulesData;
      })
      .then((d) => live && accept(d))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [accept]);

  useEffect(() => {
    if (!data || typeof window === "undefined") return;
    const m = /^#rule-([a-z0-9_]+)$/.exec(window.location.hash);
    if (!m) return;
    const area = areaOfRule(data.rules, m[1]);
    if (area) setClosed((c) => ({ ...c, [area]: false }));
    requestAnimationFrame(() => {
      const el = document.getElementById(`rule-${m[1]}`);
      el?.scrollIntoView({ block: "center" });
      el?.setAttribute("data-flash", "true");
    });
  }, [data]);

  async function send(path: string, body: unknown): Promise<boolean> {
    setBusy(true);
    try {
      const res = await apiFetch(path, { method: "PATCH", body: JSON.stringify(body) });
      if (!res.ok) throw new Error(String(res.status));
      accept((await res.json()) as RulesData);
      return true;
    } catch {
      setMsg({ ok: false, text: r.saveFailed });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function saveThresholds(h: string, m: string) {
    const problem = checkThresholds(h, m);
    if (problem !== "ok") return setMsg({ ok: false, text: r.errors[problem] });
    setMsg(null);
    if (await send("/rules/thresholds", { high_min: Number(h), medium_min: Number(m) })) {
      setMsg({ ok: true, text: r.saved });
    }
  }

  async function toggle(code: string, enabled: boolean) {
    if (!canChange) return;
    setMsg(null);
    await send(`/rules/${code}`, { enabled });
  }

  if (failed) return <p role="alert">{r.loadFailed}</p>;
  if (!data) return <p className="muted">{t.shell.loading}</p>;

  const th = data.thresholds;
  const valid = checkThresholds(high, medium) === "ok";
  const b = valid ? bands(Number(high), Number(medium)) : null;
  const changed = high !== String(th.high_min) || medium !== String(th.medium_min);
  const isDefault = th.high_min === th.default_high_min && th.medium_min === th.default_medium_min;
  const groups = rulesByArea(data.areas, data.rules)
    .map((g) => ({ ...g, shown: g.rules.filter((x) => ruleMatches({ ...x, name_en: x.name_en, name_ar: x.name_ar }, query)) }))
    .filter((g) => g.shown.length > 0);
  const searching = query.trim() !== "";
  const helper = !canChange ? "" : !changed ? r.noChanges : !valid ? r.errors[checkThresholds(high, medium) as "notNumber" | "order" | "range"] : "";

  return (
    <>
      {!canChange && <div className="banner-info" role="note">{r.readOnly}</div>}
      {!data.engine_running && (
        <div className="card" role="status">
          <p style={{ margin: 0 }}>{canChange ? r.engineOff : r.engineOffReadOnly}</p>
        </div>
      )}

      <section className="card" aria-labelledby="th-title">
        <h2 id="th-title">{r.thresholdsTitle}</h2>
        <p className="muted">{r.thresholdsIntro}</p>
        <div className="row">
          <label className="field">
            <span>{r.high}</span>
            <input inputMode="numeric" value={high} disabled={!canChange} onChange={(e) => setHigh(e.target.value)} />
          </label>
          <label className="field">
            <span>{r.medium}</span>
            <input inputMode="numeric" value={medium} disabled={!canChange} onChange={(e) => setMedium(e.target.value)} />
          </label>
        </div>
        {b && (
          <p className="muted">
            {fill(r.preview, {
              hl: b.high[0], hh: b.high[1], ml: b.medium[0], mh: b.medium[1], ll: b.low[0], lh: b.low[1],
            })}
          </p>
        )}
        <div className="row">
          <button className="btn" disabled={!canChange || busy || !changed || !valid} onClick={() => saveThresholds(high, medium)}>
            {r.save}
          </button>
          {helper && <span className="muted small" role="status">{helper}</span>}
          {canChange && !isDefault && (
            <button
              className="btn btn-quiet"
              disabled={busy}
              onClick={() => saveThresholds(String(th.default_high_min), String(th.default_medium_min))}
            >
              {fill(r.reset, { high: th.default_high_min, medium: th.default_medium_min })}
            </button>
          )}
        </div>
        {msg && (
          <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "muted" : undefined}>
            {msg.text}
          </p>
        )}
      </section>

      <section className="card" aria-labelledby="checks-title">
        <h2 id="checks-title">{r.checksTitle}</h2>
        <p className="muted">{r.checksIntro}</p>
        <label className="field">
          <span className="sr-only">{r.searchChecks}</span>
          <input type="search" placeholder={r.searchChecks} aria-label={r.searchChecks} value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <nav className="subnav" aria-label={r.groupsNav}>
          {rulesByArea(data.areas, data.rules).map(({ area, rules }) => {
            const c = onCount(rules);
            return (
              <a key={area.key} className="chip" href={`#area-${area.key}`} onClick={() => setClosed((x) => ({ ...x, [area.key]: false }))}>
                {pick(lang, area.name_en, area.name_ar)} <span className="chip-n" dir="ltr">{c.on}/{c.total}</span>
              </a>
            );
          })}
        </nav>
        {groups.length === 0 && <p className="muted">{r.searchNone}</p>}
        {groups.map(({ area, rules, shown }) => {
          const c = onCount(rules);
          return (
            <details key={area.key} id={`area-${area.key}`} className="group" open={searching || !closed[area.key]}
              onToggle={(e) => { const isOpen = e.currentTarget.open; if (!searching) setClosed((x) => ({ ...x, [area.key]: !isOpen })); }}>  {/* read the element now: it is gone when the updater runs */}
              <summary>
                <strong>{pick(lang, area.name_en, area.name_ar)}</strong>
                <span className="muted small"> · {fill(r.groupCount, { on: c.on, total: c.total })}</span>
              </summary>
              {shown.map((rule) => (
                <div key={rule.code} id={`rule-${rule.code}`} className="check-row" tabIndex={-1}>
                  <label className="check">
                    <input type="checkbox" checked={rule.enabled} disabled={busy || !canChange} onChange={(e) => toggle(rule.code, e.target.checked)} />
                    <span>{pick(lang, rule.name_en, rule.name_ar)}</span>
                  </label>
                  {data.engine_running && rule.open_findings > 0 && (
                    <Link className="badge" href={`/alerts?rule=${rule.code}`} title={fill(r.openLink, { n: rule.open_findings })}>
                      {fill(r.openFindings, { n: rule.open_findings })}
                    </Link>
                  )}
                </div>
              ))}
            </details>
          );
        })}
      </section>

      <section className="card" aria-labelledby="kb-title">
        <h2 id="kb-title">{r.knowledgeTitle}</h2>
        <p className="muted">{r.knowledgeEmpty}</p>
      </section>
    </>
  );
}
