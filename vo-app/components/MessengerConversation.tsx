"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { MessageItem } from "@/components/MessengerMessage";
import { Composer } from "@/components/MessengerComposer";
import { ConversationDetails } from "@/components/MessengerDetails";
import type { Me } from "@/lib/api";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { MessengerError, UNREAD_EVENT, call, dayKey, dayLabel, firstUnread, follows, merge, titleOf, type Detail, type Message, type Page, type Thread } from "@/lib/messenger";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";

const POLL_MS = 4_000;
const NEAR = 80; // px from the end that still count as "reading the newest"

type Props = { id: number; me: Me; retention: number; onBack: () => void; onGone: () => void; onChanged: () => void };

// One conversation: its messages (read every few seconds, only what changed), the writing box, and beside them a thread or the details.
export function MessengerConversation({ id, me, retention, onBack, onGone, onChanged }: Props) {
  const { t, lang } = useI18n();
  const m = t.messenger;
  const [detail, setDetail] = useState<Detail | null>(null);
  const [list, setList] = useState<Message[] | null>(null);
  const [more, setMore] = useState(false);
  const [failed, setFailed] = useState(false);
  const [side, setSide] = useState<"details" | number | null>(null); // a number: the thread of that message
  const [thread, setThread] = useState<Thread | null>(null);
  const [seenThreads, setSeenThreads] = useState<Record<number, number>>({});
  const [below, setBelow] = useState(false); // something new came while reading further up
  const mark = useRef(0); // my read mark when the conversation was opened: the "New" line stays there
  const rev = useRef<number | null>(null);
  const lastId = useRef(0);
  const sentRead = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const keepFrom = useRef<number | null>(null); // the height before older messages were put on top
  const placed = useRef(false);
  const threadBox = useRef<HTMLDivElement>(null);
  const sideRef = useRef(side);
  sideRef.current = side;

  const readUpTo = useCallback(() => {
    // Not before the view is placed: until then nobody knows whether the person is at the end or at the "New" line far above it.
    if (!placed.current || !atEnd.current || document.visibilityState === "hidden" || lastId.current <= sentRead.current) return;
    const to = lastId.current;
    sentRead.current = to;
    call(`/conversations/${id}/read`, "POST", { message_id: to })
      .then(() => { window.dispatchEvent(new Event(UNREAD_EVENT)); onChanged(); })
      .catch(() => { sentRead.current = 0; }); // sent again with the next read
  }, [id, onChanged]);

  const loadDetail = useCallback(async () => setDetail(await call<Detail>(`/conversations/${id}`)), [id]);

  const poll = useCallback(async (): Promise<boolean> => {
    try {
      let p: Page | null = rev.current === null ? null : await call<Page>(`/conversations/${id}/messages?since=${rev.current}`);
      if (p === null || p.reset) {
        const [d, first] = await Promise.all([call<Detail>(`/conversations/${id}`), call<Page>(`/conversations/${id}/messages`)]);
        if (rev.current === null) mark.current = d.last_read_id;
        p = first;
        setDetail(d);
        setList(first.messages);
        setMore(first.more);
      } else if (p.messages.length > 0) {
        const changed = p.messages;
        setList((l) => merge(l ?? [], changed.filter((x) => x.parent_id === null), l?.[0]?.id ?? 0));
        setThread((th) => {
          if (!th) return th;
          const parent = changed.find((x) => x.id === th.parent.id);
          return { parent: parent && parent.rev >= th.parent.rev ? parent : th.parent, replies: merge(th.replies, changed.filter((x) => x.parent_id === th.parent.id)) };
        });
        if (!atEnd.current && changed.some((x) => x.parent_id === null && x.id > lastId.current && x.author.id !== me.id)) setBelow(true);
        await loadDetail(); // pins and people
      }
      rev.current = Math.max(rev.current ?? 0, p.rev);
      lastId.current = Math.max(lastId.current, p.last_id);
      setFailed(false);
      readUpTo();
      return true;
    } catch (e) {
      if (e instanceof MessengerError && e.status === 404) onGone();
      else if (e instanceof MessengerError && e.code === "messenger_off") onChanged();
      else setFailed(true);
      return false;
    }
  }, [id, me.id, loadDetail, readUpTo, onGone, onChanged]);
  usePolling(poll, POLL_MS);

  // Where the view stands after the list changed: at the "New" line or the end the first time, where it was after older ones came on top,
  // and at the end while the person is reading the end.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || !list) return;
    if (!placed.current) {
      placed.current = true;
      const line = el.querySelector(".mg-newline");
      el.scrollTop = line instanceof HTMLElement ? Math.max(0, line.offsetTop - 60) : el.scrollHeight;
      atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR;
      setBelow(!atEnd.current && line !== null);
    } else if (keepFrom.current !== null) {
      el.scrollTop += el.scrollHeight - keepFrom.current;
      keepFrom.current = null;
    } else if (atEnd.current) el.scrollTop = el.scrollHeight;
  }, [list]);
  useEffect(() => { readUpTo(); }, [list, readUpTo]);

  const replies = thread?.replies.length ?? 0;
  useEffect(() => { if (threadBox.current) threadBox.current.scrollTop = threadBox.current.scrollHeight; }, [replies, side]);
  useEffect(() => { // what is read in an open thread is not "new" under its message any more
    const last = thread?.replies.at(-1)?.id;
    if (thread && last) setSeenThreads((s) => (s[thread.parent.id] === last ? s : { ...s, [thread.parent.id]: last }));
  }, [thread]);

  function toEnd() {
    const el = box.current;
    if (el) el.scrollTop = el.scrollHeight;
  }

  function onScroll() {
    const el = box.current;
    if (!el) return;
    atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR;
    if (atEnd.current) { setBelow(false); readUpTo(); }
  }

  async function older() {
    const first = list?.[0];
    if (!first) return;
    try {
      const p = await call<Page>(`/conversations/${id}/messages?before=${first.id}`);
      keepFrom.current = box.current?.scrollHeight ?? null;
      setList((l) => merge(p.messages, l ?? []));
      setMore(p.more);
    } catch {
      setFailed(true);
    }
  }

  async function openThread(parent: Message) {
    setSide(parent.id);
    setThread({ parent, replies: [] });
    try {
      const th = await call<Thread>(`/messages/${parent.id}/thread`);
      if (sideRef.current === parent.id) setThread((now) => ({ parent: th.parent, replies: merge(th.replies, now?.parent.id === parent.id ? now.replies : []) }));
    } catch {
      setFailed(true);
    }
  }
  const closeSide = () => { setSide(null); setThread(null); };

  async function send(body: string, mentions: string[], parent_id: number | null) {
    const x = await call<Message>(`/conversations/${id}/messages`, "POST", { body, mentions, parent_id });
    if (parent_id === null) {
      atEnd.current = true; // my own message is always shown
      setList((l) => merge(l ?? [], [x]));
    } else setThread((th) => (th && th.parent.id === parent_id ? { ...th, replies: merge(th.replies, [x]) } : th));
    void poll();
    onChanged();
  }

  if (!detail || !list) {
    return <section className="mg-talk"><div className="mg-none">{failed ? <p className="error" role="alert">{m.loadFailed}</p> : <p className="muted">{m.loading}</p>}</div></section>;
  }

  const c = detail.conversation;
  const title = titleOf(c);
  const line = firstUnread(list, mark.current, me.id);
  const isNew = (x: Message) => x.last_reply_id !== null && x.last_reply_id > Math.max(mark.current, seenThreads[x.id] ?? 0);
  const shared = { me: me.id, members: detail.members, archived: c.archived, onChanged: () => void poll() };

  return (
    <>
      <section className="mg-talk" aria-label={title} data-covered={side !== null}>
        <header className="mg-head">
          <button type="button" className="icon-btn mg-back" onClick={onBack} aria-label={m.back}><span aria-hidden="true">‹</span></button>
          <div className="mg-title">
            <h2 dir="auto">{c.kind === "channel" && "# "}{title}</h2>
            <small className="muted" dir="auto">{c.topic || (c.kind === "direct" ? t.messenger.form.kinds.direct : countText(m.members, detail.members.length, lang))}</small>
          </div>
          <button type="button" className="btn btn-quiet" aria-expanded={side === "details"} onClick={() => { setThread(null); setSide(side === "details" ? null : "details"); }}>{m.details}</button>
        </header>
        {failed && <p className="error mg-note" role="alert">{m.loadFailed}</p>}
        <div className="mg-messages" ref={box} onScroll={onScroll} tabIndex={0} role="log" aria-label={title}>
          {more && <button type="button" className="btn btn-quiet mg-older" onClick={() => void older()}>{m.older}</button>}
          {list.length === 0 && <p className="muted">{m.start}</p>}
          {list.map((x, i) => {
            const prev = list[i - 1];
            const newDay = !prev || dayKey(prev.created_at) !== dayKey(x.created_at);
            return (
              <div key={x.id}>
                {newDay && <p className="mg-day"><span>{dayLabel(x.created_at, lang, m)}</span></p>}
                {x.id === line && <p className="mg-newline"><span>{m.newLine}</span></p>}
                <MessageItem {...shared} message={x} compact={!newDay && x.id !== line && follows(prev, x)} onThread={() => void openThread(x)} hasNewReplies={isNew(x)} />
              </div>
            );
          })}
        </div>
        {below && <button type="button" className="btn mg-jump" onClick={toEnd}>{m.jump} ↓</button>}
        {c.archived ? <p className="muted mg-note">{m.archivedNote}</p> : (
          <Composer draftKey={`${me.id}:c${id}`} members={detail.members.filter((p) => p.id !== me.id)} label={fill(m.write, { name: title })} onSend={(b, who) => send(b, who, null)} />
        )}
      </section>

      {side !== null && (
        <aside className="mg-side" aria-label={side === "details" ? m.details : m.thread} onKeyDown={(e) => { if (e.key === "Escape" && !e.defaultPrevented) closeSide(); }}>
          <header className="mg-head">
            <h2>{side === "details" ? m.details : m.thread}</h2>
            <button type="button" className="icon-btn" autoFocus onClick={closeSide} aria-label={m.closeSide}>×</button>
          </header>
          {side === "details" ? (
            <ConversationDetails detail={detail} me={me} retention={retention} onReload={() => { void loadDetail().catch(onGone); onChanged(); }} onLeft={onGone} onPinsChanged={() => void poll()} />
          ) : thread && (
            <>
              <div className="mg-messages" ref={threadBox} tabIndex={0} role="log" aria-label={m.thread}>
                <MessageItem {...shared} message={thread.parent} />
                <p className="mg-day"><span>{countText(m.replies, thread.replies.filter((x) => !x.deleted).length, lang)}</span></p>
                {thread.replies.map((x, i) => <MessageItem key={x.id} {...shared} message={x} compact={follows(thread.replies[i - 1], x)} />)}
              </div>
              {!c.archived && <Composer key={thread.parent.id} draftKey={`${me.id}:t${thread.parent.id}`} members={detail.members.filter((p) => p.id !== me.id)} label={m.writeReply} onSend={(b, who) => send(b, who, thread.parent.id)} />}
            </>
          )}
        </aside>
      )}
    </>
  );
}
