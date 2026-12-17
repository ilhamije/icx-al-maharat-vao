"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";
import { MessengerConversation } from "@/components/MessengerConversation";
import { NewConversation } from "@/components/MessengerDialogs";
import type { Me } from "@/lib/api";
import { useI18n } from "@/lib/i18n/provider";
import { MessengerError, call, sections, titleOf, type Conversation, type ConversationList } from "@/lib/messenger";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";

const LIST_MS = 20_000;

// The team messenger (the scope's S12): the conversations, the open one, and beside it a thread or the details. On a phone one of them at a time.
export function MessengerView({ me }: { me: Me }) {
  const { t, lang } = useI18n();
  const m = t.messenger;
  const router = useRouter();
  const pathname = usePathname();
  const raw = Number(useSearchParams().get("c"));
  const openId = Number.isInteger(raw) && raw > 0 ? raw : null; // in the address: the back button of a phone goes back to the list
  const [list, setList] = useState<ConversationList | null>(null);
  const [state, setState] = useState<"ok" | "failed" | "off">("ok");
  const [note, setNote] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      setList(await call<ConversationList>("/conversations"));
      setState("ok");
      return true;
    } catch (e) {
      setState(e instanceof MessengerError && e.code === "messenger_off" ? "off" : "failed");
      return false;
    }
  }, []);
  usePolling(load, LIST_MS);

  const open = useCallback((id: number | null) => {
    setNote(null);
    router.push(id === null ? pathname : `${pathname}?c=${id}`, { scroll: false });
  }, [router, pathname]);
  const gone = useCallback(() => {
    router.replace(pathname, { scroll: false });
    setNote(m.gone);
    void load();
  }, [router, pathname, load, m.gone]);
  const refresh = useCallback(() => void load(), [load]);

  async function join(id: number) {
    try {
      await call(`/conversations/${id}/join`, "POST");
      await load();
      open(id);
    } catch {
      setNote(m.actionFailed);
    }
  }

  if (state === "off") {
    return (
      <div className="empty-state">
        <h1>{m.offTitle}</h1>
        <p>{m.offBody}</p>
        {me.capabilities.includes("switch_messenger") && <Link className="link" href="/admin">{t.nav.admin}</Link>}
      </div>
    );
  }
  if (!list) return state === "failed" ? <p className="error" role="alert">{m.loadFailed}</p> : <p className="muted">{m.loading}</p>;

  const heading = { channel: m.channels, group: m.groups, direct: m.directs, archived: m.archivedList };
  const item = (c: Conversation) => (
    <li key={c.id}>
      <button type="button" className="mg-item" aria-current={c.id === openId ? "true" : undefined} data-unread={c.unread > 0 && !c.muted ? "true" : undefined} onClick={() => open(c.id)}>
        <i aria-hidden="true">{c.kind === "channel" ? "#" : titleOf(c).trim().charAt(0)}</i>
        <span className="mg-item-name" dir="auto">{titleOf(c)}</span>
        {c.unread > 0 && (
          <>
            <span className={c.mentioned ? "nav-badge nav-badge-red" : "nav-badge"} data-muted={c.muted ? "true" : undefined} aria-hidden="true">{c.unread > 99 ? "99+" : c.unread}</span>
            <span className="sr-only">{countText(m.unread, c.unread, lang)}{c.mentioned && `, ${m.mentionsYou}`}</span>
          </>
        )}
      </button>
    </li>
  );

  return (
    <div className="mg" data-open={openId !== null}>
      <nav className="mg-list" aria-label={m.title}>
        <header className="mg-head">
          <h1>{m.title}</h1>
          <button type="button" className="btn" onClick={() => setCreating(true)}>{m.newButton}</button>
        </header>
        <div className="mg-scroll">
          {note && <p className="error" role="alert">{note}</p>}
          {state === "failed" && <p className="error" role="alert">{m.loadFailed}</p>}
          {list.conversations.length === 0 && <p className="muted">{m.empty}</p>}
          {sections(list.conversations).map((s) =>
            s.key === "archived" ? (
              <details key={s.key} className="mg-archived"><summary>{heading[s.key]}</summary><ul>{s.items.map(item)}</ul></details>
            ) : (
              <section key={s.key} aria-label={heading[s.key]}><h2 className="eyebrow">{heading[s.key]}</h2><ul>{s.items.map(item)}</ul></section>
            ),
          )}
          {list.joinable.length > 0 && (
            <section aria-label={m.joinable}>
              <h2 className="eyebrow">{m.joinable}</h2>
              <ul>
                {list.joinable.map((c) => (
                  <li key={c.id} className="mg-join">
                    <span><b dir="auto"># {c.name}</b>{c.topic && <small className="muted" dir="auto">{c.topic}</small>}</span>
                    <button type="button" className="btn btn-quiet" onClick={() => void join(c.id)} aria-label={`${m.join}: ${c.name}`}>{m.join}</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </nav>

      {openId === null ? (
        <div className="mg-none"><p className="muted">{m.pick}</p></div>
      ) : (
        <MessengerConversation key={openId} id={openId} me={me} retention={list.retention_days} onBack={() => open(null)} onGone={gone} onChanged={refresh} />
      )}

      {creating && (
        <NewConversation meId={me.id} mayCreateChannel={list.may_create_channel} onClose={() => setCreating(false)}
          onMade={(c) => { setCreating(false); void load(); open(c.id); }} />
      )}
    </div>
  );
}
