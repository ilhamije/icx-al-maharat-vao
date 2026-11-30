import { readFileSync } from "node:fs";

// The pieces of the system exactly as the backend lists them (vo-api/app/activity_logic.py, NODES). Tests only: they use this to prove the screens agree
// with the backend instead of repeating its list.
export function backendNodes(): { key: string; built: boolean }[] {
  const src = readFileSync(new URL("../../../vo-api/app/activity_logic.py", import.meta.url), "utf8");
  const start = src.indexOf("NODES:");
  const block = src.slice(start, src.indexOf("STATES", start));
  return [...block.matchAll(/\("(\w+)", (True|False)\)/g)].map((m) => ({ key: m[1], built: m[2] === "True" }));
}
