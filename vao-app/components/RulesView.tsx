"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { fill, pick } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { bands, checkThresholds, rulesByArea, type RulesData } from "@/lib/rules";

export function RulesView() {
  const { t, lang } = useI18n();
  const r = t.rules;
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

  return (
    <>
      {!data.engine_running && (
        <div className="card" role="status">
          <p style={{ margin: 0 }}>{r.engineOff}</p>
        </div>
      )}

      <section className="card" aria-labelledby="th-title">
        <h2 id="th-title">{r.thresholdsTitle}</h2>
        <p className="muted">{r.thresholdsIntro}</p>
        <div className="row">
          <label className="field">
            <span>{r.high}</span>
            <input inputMode="numeric" value={high} onChange={(e) => setHigh(e.target.value)} />
          </label>
          <label className="field">
            <span>{r.medium}</span>
            <input inputMode="numeric" value={medium} onChange={(e) => setMedium(e.target.value)} />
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
          <button className="btn" disabled={busy || !changed} onClick={() => saveThresholds(high, medium)}>
            {r.save}
          </button>
          {!isDefault && (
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
        {rulesByArea(data.areas, data.rules).map(({ area, rules }) => (
          <fieldset key={area.key} style={{ border: 0, padding: 0, margin: "0 0 1rem" }}>
            <legend style={{ fontWeight: 600, marginBlockEnd: ".4rem" }}>{pick(lang, area.name_en, area.name_ar)}</legend>
            {rules.map((rule) => (
              <label key={rule.code} className="check">
                <input
                  type="checkbox"
                  checked={rule.enabled}
                  disabled={busy}
                  onChange={(e) => toggle(rule.code, e.target.checked)}
                />
                <span>
                  {pick(lang, rule.name_en, rule.name_ar)}
                  {rule.open_findings > 0 && (
                    <span className="badge">{fill(r.openFindings, { n: rule.open_findings })}</span>
                  )}
                </span>
              </label>
            ))}
          </fieldset>
        ))}
      </section>

      <section className="card" aria-labelledby="kb-title">
        <h2 id="kb-title">{r.knowledgeTitle}</h2>
        <p className="muted">{r.knowledgeEmpty}</p>
      </section>
    </>
  );
}
