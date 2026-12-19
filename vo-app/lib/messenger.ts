import type { Messages } from "./i18n";
import type { Lang } from "./i18n";
import { apiFetch } from "./api";
import { TIME_ZONE, browserZone, formatDate } from "./format";
import { fill } from "./findings";
import { toLocalInput, type MissionDraft } from "./missions";

// GET /messenger and friends (vo-api app/routers/messenger.py), the team messenger of the scope's section 12.
export type Person = { id: string; name: string };
export type Contact = Person & { role: string };
export type Kind = "channel" | "group" | "direct";
export type Conversation = {
  id: number;
  kind: Kind;
  name: string | null;
  topic: string | null;
  other: Person | null;
  archived: boolean;
  muted: boolean;
  unread: number;
  mentioned: boolean;
  last_message_at: string | null;
};
export type Joinable = { id: number; name: string; topic: string | null };
export type ConversationList = { conversations: Conversation[]; joinable: Joinable[]; may_create_channel: boolean; retention_days: number };
export type Message = {
  id: number;
  author: Person;
  parent_id: number | null;
  body: string;
  mentions: Person[];
  pinned: boolean;
  edited: boolean;
  deleted: boolean;
  created_at: string;
  replies: number;
  last_reply_id: number | null;
  rev: number;
};
export type Page = { rev: number; last_id: number; messages: Message[]; more: boolean; reset: boolean };
export type Member = Person & { role: "owner" | "member"; active: boolean };
export type Detail = { conversation: Conversation; members: Member[]; pinned: Message[]; last_read_id: number; may_manage: boolean };
export type Thread = { parent: Message; replies: Message[] };

export const BODY_MAX = 4000;
export const UNREAD_EVENT = "vo:messenger-read"; // the menu's badge reads its count again

// A refused call, with the API's own code ("messenger_off", "too_fast", ...) when it gave one.
export class MessengerError extends Error {
  constructor(public status: number, public code: string | null) {
    super(`${status} ${code ?? ""}`);
  }
}

export async function call<T>(path: string, method: "GET" | "POST" | "PATCH" | "DELETE" = "GET", body?: unknown): Promise<T> {
  const r = await apiFetch(`/messenger${path}`, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
  if (!r.ok) {
    const detail = ((await r.json().catch(() => ({}))) as { detail?: { code?: string } }).detail;
    throw new MessengerError(r.status, detail?.code ?? null);
  }
  return (r.status === 204 ? undefined : await r.json()) as T;
}

export const titleOf = (c: Conversation): string => (c.kind === "direct" ? c.other?.name : c.name) ?? "?";

// The list on the left: what was written in last comes first, in each kind; archived ones apart.
export function sections(items: readonly Conversation[]): { key: "channel" | "group" | "direct" | "archived"; items: Conversation[] }[] {
  const byTime = [...items].sort((a, b) => (b.last_message_at ?? "").localeCompare(a.last_message_at ?? "") || b.id - a.id);
  return (["channel", "group", "direct", "archived"] as const)
    .map((key) => ({ key, items: byTime.filter((c) => (key === "archived" ? c.archived : !c.archived && c.kind === key)) }))
    .filter((s) => s.items.length > 0);
}

// New and changed messages put into a list that is in order of id. Of two copies the one with the higher rev stays, so a slow answer never
// brings back an older text. A changed message from before the part that is loaded is left out (it comes with its page).
export function merge(list: readonly Message[], changed: readonly Message[], loadedFrom = 0): Message[] {
  const byId = new Map(list.map((m) => [m.id, m]));
  for (const m of changed) {
    const old = byId.get(m.id);
    if (old ? m.rev >= old.rev : m.id >= loadedFrom) byId.set(m.id, m);
  }
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

export type Segment = { kind: "text" | "link" | "mention"; text: string };
const LINK = /https?:\/\/[^\s<>"]+/g;

// A message cut into plain text, web addresses and names. Everything is drawn as text: a link is made only for http and https.
export function segments(body: string, mentions: readonly Person[]): Segment[] {
  const names = [...new Set(mentions.map((p) => `@${p.name}`))].sort((a, b) => b.length - a.length); // "@Ali Hassan" before "@Ali"
  const out: Segment[] = [];
  const text = (s: string) => {
    let rest = s;
    while (rest) {
      const hit = names.map((n) => ({ n, at: rest.indexOf(n) })).filter((h) => h.at >= 0).sort((a, b) => a.at - b.at || b.n.length - a.n.length)[0];
      if (!hit) break;
      if (hit.at > 0) out.push({ kind: "text", text: rest.slice(0, hit.at) });
      out.push({ kind: "mention", text: hit.n });
      rest = rest.slice(hit.at + hit.n.length);
    }
    if (rest) out.push({ kind: "text", text: rest });
  };
  let from = 0;
  for (const m of body.matchAll(LINK)) {
    const url = m[0].replace(/[.,;:!?)\]}'،؛؟»]+$/, ""); // the full stop after an address is not part of it
    text(body.slice(from, m.index));
    out.push({ kind: "link", text: url });
    from = m.index + url.length;
  }
  text(body.slice(from));
  return out;
}

// Who is named in a text: the members whose "@Name" stands in it, the longest name first.
export function mentionsIn(body: string, members: readonly Person[]): string[] {
  const named = new Set(segments(body, members).filter((s) => s.kind === "mention").map((s) => s.text.slice(1)));
  return members.filter((p) => named.has(p.name)).map((p) => p.id);
}

// The "@..." being typed just before the caret, or null.
export function mentionAt(text: string, caret: number): { start: number; query: string } | null {
  const m = /(?:^|\s)@([^\s@]{0,40})$/.exec(text.slice(0, caret));
  return m ? { start: caret - m[1].length - 1, query: m[1] } : null;
}

// People with a word of their name that starts with what was typed.
export function matchPeople<P extends Person>(people: readonly P[], query: string): P[] {
  const q = query.trim().toLocaleLowerCase();
  if (!q) return [...people];
  return people.filter((p) => {
    const name = p.name.toLocaleLowerCase();
    return name.startsWith(q) || name.includes(` ${q}`);
  });
}

const DAY = { year: "numeric", month: "2-digit", day: "2-digit" } as const;
export const dayKey = (iso: string | Date, zone = browserZone()): string => new Intl.DateTimeFormat("en-CA", { timeZone: zone, ...DAY }).format(new Date(iso));

export function dayLabel(iso: string, lang: Lang, t: Messages["messenger"], now = new Date(), zone = browserZone()): string {
  const key = dayKey(iso, zone);
  if (key === dayKey(now, zone)) return t.today;
  if (key === dayKey(new Date(now.getTime() - 86_400_000), zone)) return t.yesterday;
  return formatDate(iso, lang, zone);
}

// "16:26", the reader's own time; the full date and the Saudi time are in the title.
export function timeOf(iso: string, zone = browserZone()): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

const CLOSE_MS = 5 * 60_000;
// A message right after another one of the same person is drawn without the name again.
export function follows(prev: Message | undefined, m: Message): boolean {
  return prev !== undefined && prev.author.id === m.author.id && dayKey(prev.created_at) === dayKey(m.created_at)
    && Date.parse(m.created_at) - Date.parse(prev.created_at) < CLOSE_MS;
}

// Where the "New" line goes: before the first message after my mark that somebody else wrote.
export function firstUnread(list: readonly Message[], mark: number, me: string): number | null {
  return list.find((m) => m.id > mark && m.author.id !== me && !m.deleted)?.id ?? null;
}

// A short title from a message: its first sentence (or first line), cut at a word when it is long. A message is often several sentences, and a
// mission's or a reminder's title is read on a card.
export const MESSAGE_TITLE_MAX = 100;
export function messageTitle(body: string): string {
  const one = body.trim().split(/\n/)[0].replace(/\s+/g, " ").trim();
  const sentence = one.match(/^.+?[.!?؟](?=\s|$)/u)?.[0] ?? one;
  if (sentence.length <= MESSAGE_TITLE_MAX) return sentence;
  const cut = sentence.slice(0, MESSAGE_TITLE_MAX - 1);
  const space = cut.lastIndexOf(" ");
  return `${space > MESSAGE_TITLE_MAX / 2 ? cut.slice(0, space) : cut}…`;
}

// When a message was written, for a mission's detail: the office's day and time (Riyadh), one zone for every reader of the mission.
export const writtenAt = (iso: string, lang: Lang): string => `${formatDate(iso, lang)} ${timeOf(iso, TIME_ZONE)}`;

// A message turned into work (SOW S12 "convert a message into a task", R17; 2026-12-19). The form opens filled in and the person decides what
// stays: the title is the message's first sentence, the detail is the whole text with who wrote it and when. The conversation's name is left
// out on purpose: a mission is read by everyone who sees missions, a conversation only by its members.
export function missionDraftOf(x: Message, fromLine: string, when: string): MissionDraft {
  const line = fill(fromLine, { name: x.author.name, when });
  return { title: messageTitle(x.body), detail: `${x.body.trim()}\n\n${line}`, source: "message", message_id: x.id };
}

// A reminder's first time: tomorrow at 09:00, the person's own clock (the start of a working day; the person can change it).
export function tomorrowAtNine(now = new Date()): string {
  const d = new Date(now);
  d.setDate(d.getDate() + 1);
  d.setHours(9, 0, 0, 0);
  return toLocalInput(d.toISOString());
}
