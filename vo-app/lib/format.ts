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

// Amounts of a journal line are shown as a plain number (the currency is in the table header or the totals row).
export function formatAmount(amount: number | string, lang: Lang): string {
  const n = typeof amount === "string" ? Number(amount.replace(/,/g, "")) : amount;
  if (!Number.isFinite(n)) return String(amount);
  return new Intl.NumberFormat(localeFor(lang), { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
}

// "AST" for Riyadh (Arabia Standard Time, which Intl would print as GMT+3); any other zone as Intl names it.
function zoneLabel(date: Date, locale: string, timeZone: string): string {
  if (timeZone === "Asia/Riyadh") return "AST";
  return new Intl.DateTimeFormat(locale, { timeZone, timeZoneName: "short" }).formatToParts(date).find((p) => p.type === "timeZoneName")?.value ?? timeZone;
}

// "28/11/2026, 16:26 AST"
export function formatDateTime(iso: string | null | undefined, _lang: Lang, timeZone = TIME_ZONE): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const locale = DATE_LOCALE;
  const text = new Intl.DateTimeFormat(locale, {
    timeZone, day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(d);
  return `${text} ${zoneLabel(d, locale, timeZone)}`;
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
