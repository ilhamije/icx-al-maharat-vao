export type Area = { key: string; name_en: string; name_ar: string };
export type Rule = {
  code: string;
  area: string;
  name_en: string;
  name_ar: string;
  enabled: boolean;
  open_findings: number;
};
export type Thresholds = {
  high_min: number;
  medium_min: number;
  default_high_min: number;
  default_medium_min: number;
};
export type RulesData = {
  areas: Area[];
  rules: Rule[];
  thresholds: Thresholds;
  engine_running: boolean;
};

export function rulesByArea(areas: Area[], rules: Rule[]): { area: Area; rules: Rule[] }[] {
  return areas
    .map((area) => ({ area, rules: rules.filter((r) => r.area === area.key) }))
    .filter((g) => g.rules.length > 0);
}

// Whole numbers only. High must be above medium; medium at least 1; high at most 100.
// Returns the first problem or "ok". The server checks the same rule.
export function checkThresholds(high: string, medium: string): "ok" | "notNumber" | "order" | "range" {
  if (!/^\d{1,3}$/.test(high.trim()) || !/^\d{1,3}$/.test(medium.trim())) return "notNumber";
  const h = Number(high);
  const m = Number(medium);
  if (m < 1 || h > 100) return "range";
  if (m >= h) return "order";
  return "ok";
}

// The score bands the two numbers make, for the preview line.
export function bands(high: number, medium: number) {
  return { high: [high, 100], medium: [medium, high - 1], low: [0, medium - 1] } as const;
}

// Search over both languages and the code, any case. An empty search matches everything.
export function ruleMatches(rule: Rule, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [rule.name_en, rule.name_ar, rule.code].some((v) => v.toLowerCase().includes(q));
}

export function onCount(rules: Rule[]): { on: number; total: number } {
  return { on: rules.filter((r) => r.enabled).length, total: rules.length };
}

// The group a check belongs to, for opening it when someone arrives with #rule-<code> in the address.
export function areaOfRule(rules: Rule[], code: string): string | null {
  return rules.find((r) => r.code === code)?.area ?? null;
}
