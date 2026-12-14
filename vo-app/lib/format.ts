// One place for how numbers, money and dates are written, so the same figure never looks different on two screens.
// Latin digits in both languages (the rest of the app, the scores and the record numbers, uses them), Gregorian calendar.
import type { Lang } from "./i18n";

// The client's time zone and the default currency. Per-client values come from build-time variables, like the client name
// (Next.js inlines NEXT_PUBLIC_* only when they are written out in full).
export const TIME_ZONE = process.env.NEXT_PUBLIC_TIMEZONE || "Asia/Riyadh";
export const DEFAULT_CURRENCY = process.env.NEXT_PUBLIC_DEFAULT_CURRENCY || "SAR";

export function localeFor(lang: Lang): string {
  return lang === "ar" ? "ar-SA-u-nu-latn-ca-gregory" : "en-GB";
}

// Dates are written the same way in both languages, "28/11/2026, 16:26 AST": the Arabic locale adds Arabic punctuation and
// direction marks that scramble a date inside right-to-left text. (Words like "2 hours ago" do follow the language.)
const DATE_LOCALE = "en-GB";

// "SAR 12,500.00". The currency is always shown, as its code: the symbol of the riyal is not the same in every font.
export function formatMoney(amount: number | string, currency: string | null | undefined, lang: Lang): string {
  const n = typeof amount === "string" ? Number(amount.replace(/,/g, "")) : amount;
  if (!Number.isFinite(n)) return String(amount);
  return new Intl.NumberFormat(localeFor(lang), {
    style: "currency",
    currency: currency || DEFAULT_CURRENCY,
    currencyDisplay: "code",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(n);
}

// A big figure at a glance, as the scope of work's cards write it: "15.4M", "742.3K", "980". One decimal at most, Latin digits, no currency
// (the card prints the currency beside it, smaller). The exact amount is always given too (as the card's title and to screen readers).
// The same in both languages: the Arabic compact words ("ألف", "مليون") inside a left-to-right figure scramble its order.
export function formatCompact(amount: number): string {
  if (!Number.isFinite(amount)) return String(amount);
  // written by hand: Intl's compact notation is "413K" in one engine and "413k" in another
  const abs = Math.abs(amount);
  const [div, unit] = abs >= 1e9 ? [1e9, "B"] : abs >= 1e6 ? [1e6, "M"] : abs >= 1e3 ? [1e3, "K"] : [1, ""];
  const v = (Math.sign(amount) * Math.round((abs / div) * 10)) / 10; // half away from zero, the same for a credit and a debit
  const text = Number.isInteger(v) ? String(v) : v.toFixed(1);
  return `${text}${unit}`;
}

// Amounts of a journal line are shown as a plain number (the currency is in the table header or the totals row).
export function formatAmount(amount: number | string, lang: Lang): string {
  const n = typeof amount === "string" ? Number(amount.replace(/,/g, "")) : amount;
  if (!Number.isFinite(n)) return String(amount);
  return new Intl.NumberFormat(localeFor(lang), { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
}

// The zone of the person looking at the screen, from the browser. No per-user setting (decided 2026-12-03, my default).
export function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || TIME_ZONE;
  } catch {
    return TIME_ZONE;
  }
}

// Zone name -> country code, so a time is labelled by COUNTRY ("Indonesia"), never by city or "AST". Only the zones where the client's staff and
// developers are likely to be; a zone not listed is labelled by its offset ("GMT+7"), which is true and needs no guess.
const ZONE_COUNTRY: Record<string, string> = {
  "Asia/Riyadh": "SA", "Asia/Dubai": "AE", "Asia/Muscat": "OM", "Asia/Kuwait": "KW", "Asia/Qatar": "QA", "Asia/Bahrain": "BH", "Asia/Baghdad": "IQ",
  "Asia/Amman": "JO", "Asia/Beirut": "LB", "Asia/Damascus": "SY", "Asia/Aden": "YE", "Asia/Tehran": "IR", "Asia/Jerusalem": "IL", "Europe/Istanbul": "TR",
  "Africa/Cairo": "EG", "Africa/Khartoum": "SD", "Africa/Tripoli": "LY", "Africa/Tunis": "TN", "Africa/Algiers": "DZ", "Africa/Casablanca": "MA",
  "Africa/Nairobi": "KE", "Africa/Lagos": "NG", "Africa/Johannesburg": "ZA",
  "Asia/Jakarta": "ID", "Asia/Pontianak": "ID", "Asia/Makassar": "ID", "Asia/Jayapura": "ID",
  "Asia/Kolkata": "IN", "Asia/Calcutta": "IN", "Asia/Karachi": "PK", "Asia/Dhaka": "BD", "Asia/Colombo": "LK", "Asia/Kathmandu": "NP",
  "Asia/Singapore": "SG", "Asia/Kuala_Lumpur": "MY", "Asia/Bangkok": "TH", "Asia/Ho_Chi_Minh": "VN", "Asia/Manila": "PH",
  "Asia/Shanghai": "CN", "Asia/Hong_Kong": "HK", "Asia/Tokyo": "JP", "Asia/Seoul": "KR", "Australia/Sydney": "AU", "Australia/Perth": "AU",
  "Pacific/Auckland": "NZ",
  "Europe/London": "GB", "Europe/Dublin": "IE", "Europe/Paris": "FR", "Europe/Berlin": "DE", "Europe/Madrid": "ES", "Europe/Rome": "IT",
  "Europe/Amsterdam": "NL", "Europe/Brussels": "BE", "Europe/Zurich": "CH", "Europe/Moscow": "RU", "Europe/Kyiv": "UA",
  "America/New_York": "US", "America/Chicago": "US", "America/Denver": "US", "America/Los_Angeles": "US", "America/Toronto": "CA", "America/Sao_Paulo": "BR",
};

function offsetLabel(date: Date, timeZone: string): string {
  const raw = new Intl.DateTimeFormat("en-GB", { timeZone, timeZoneName: "shortOffset" }).formatToParts(date).find((p) => p.type === "timeZoneName")?.value ?? timeZone;
  return raw === "GMT" ? "GMT+0" : raw;
}

// "Indonesia" / "إندونيسيا" in the language of the screen; the offset when the zone is not in the list.
export function zoneLabel(date: Date, timeZone: string, lang: Lang): string {
  const code = ZONE_COUNTRY[timeZone];
  if (!code) return offsetLabel(date, timeZone);
  try {
    return new Intl.DisplayNames(lang === "ar" ? "ar" : "en", { type: "region" }).of(code) ?? offsetLabel(date, timeZone);
  } catch {
    return offsetLabel(date, timeZone);
  }
}

function clock(d: Date, timeZone: string): { day: string; time: string } {
  const parts = new Intl.DateTimeFormat(DATE_LOCALE, { timeZone, day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return { day: `${get("day")}/${get("month")}/${get("year")}`, time: `${get("hour") === "24" ? "00" : get("hour")}:${get("minute")}` };
}

// In the user's zone, with the Saudi time next to it when the user is outside Saudi Arabia (the zone the client's books are kept in):
//   in Saudi Arabia:  "28/11/2026, 16:26 Saudi Arabia"
//   in Indonesia:     "28/11/2026, 20:26 Indonesia · 16:26 Saudi Arabia"   (the Saudi part carries its date only when the day differs)
// The offsets are compared at that moment, so a zone that shares Saudi time (Kuwait, Qatar) gets one time, not two.
// In Arabic text the string is closed in a left-to-right isolate (U+2066 ... U+2069), or the country names, which are right-to-left, pull the two
// times and the date into the wrong order inside a right-to-left table cell.
export function formatDateTime(iso: string | null | undefined, lang: Lang, userZone: string = browserZone(), saudiZone: string = TIME_ZONE): string {
  const text = formatDateTimePlain(iso, lang, userZone, saudiZone);
  return text && lang === "ar" ? `\u2066${text}\u2069` : text;
}

// Each Arabic country name is its own right-to-left isolate (U+2067 ... U+2069), or two names with a time between them merge into one run.
const label = (d: Date, zone: string, lang: Lang) => {
  const name = zoneLabel(d, zone, lang);
  return lang === "ar" && /[\u0600-\u06FF]/.test(name) ? `\u2067${name}\u2069` : name;
};

function formatDateTimePlain(iso: string | null | undefined, lang: Lang, userZone: string, saudiZone: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const mine = clock(d, userZone);
  const saudi = clock(d, saudiZone);
  const first = `${mine.day}, ${mine.time} ${label(d, userZone, lang)}`;
  if (mine.day === saudi.day && mine.time === saudi.time) return first;
  return `${first} · ${saudi.day === mine.day ? saudi.time : `${saudi.day}, ${saudi.time}`} ${label(d, saudiZone, lang)}`;
}

export function formatDate(iso: string | null | undefined, _lang: Lang, timeZone = TIME_ZONE): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat(DATE_LOCALE, { timeZone, day: "2-digit", month: "2-digit", year: "numeric" }).format(d);
}

// "Nov 26" / "نوفمبر 26" from a YYYY-MM key. The month name follows the language; the year is two digits so twelve labels stay short.
export function formatMonth(key: string, lang: Lang): string {
  const m = /^(\d{4})-(\d{2})$/.exec(key);
  if (!m) return key;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, 15));
  if (Number.isNaN(d.getTime())) return key;
  return new Intl.DateTimeFormat(localeFor(lang), { timeZone: "UTC", month: "short", year: "2-digit" }).format(d);
}

// "2 hours ago", "yesterday". Older than a month: the date itself.
export function formatRelative(iso: string | null | undefined, lang: Lang, now: Date = new Date(), timeZone = TIME_ZONE): string {
  if (!iso) return "";
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "";
  const seconds = Math.round((then.getTime() - now.getTime()) / 1000);
  const abs = Math.abs(seconds);
  const rtf = new Intl.RelativeTimeFormat(localeFor(lang), { numeric: "auto" });
  if (abs < 45) return rtf.format(0, "second");
  if (abs < 3600) return rtf.format(Math.round(seconds / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(seconds / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(seconds / 86400), "day");
  return formatDate(iso, lang, timeZone);
}

// The link to a record in Odoo, or null when no Odoo address is configured or the finding names no record.
// The `/web#...` form works from Odoo 14 up; newer versions redirect it to their own address style.
export function odooRecordUrl(base: string | undefined, model: string | null | undefined, id: number | null | undefined): string | null {
  const root = (base ?? "").trim().replace(/\/+$/, "");
  if (!root || !model || !id) return null;
  if (!/^https?:\/\//.test(root) || !/^[a-z0-9_.]+$/.test(model)) return null;
  return `${root}/web#id=${id}&model=${model}&view_type=form`;
}

export const ODOO_URL = process.env.NEXT_PUBLIC_ODOO_URL || "";
