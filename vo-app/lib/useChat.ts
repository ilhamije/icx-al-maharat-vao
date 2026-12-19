"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { OPEN_SPEND, spendRefusal, turnsFrom, withAction, type ChatReply, type ProposedAction, type SessionDetail, type SessionSummary, type SpendState, type Turn } from "@/lib/chat";
import { useI18n } from "@/lib/i18n/provider";
import type { PageContext } from "@/lib/pageContext";

// The chat behind the floating widget. Same API and same storage as before (GET /chat/status, /chat/sessions, POST /chat): only the screen moved.
// Only the question, the conversation id and the optional page context go to the server; it reads the earlier turns from its own record.
export function useChat() {
  const { t } = useI18n();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [retention, setRetention] = useState(90);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [active, setActive] = useState<string | null>(null); // null = a new conversation that has not been answered yet
  const [note, setNote] = useState<string | null>(null);
  const [spend, setSpend] = useState<SpendState>(OPEN_SPEND); // a reached spend cap stops new questions until it resets
  const [paused, setPaused] = useState(false); // the control tower's switch: no question goes to the model until it is resumed

  const loadList = useCallback(async () => {
    try {
      const r = await apiFetch("/chat/sessions");
      if (r.ok) setSessions((await r.json()) as SessionSummary[]);
    } catch {
      // the list is a convenience; the conversation itself still works
    }
  }, []);

  useEffect(() => {
    apiFetch("/chat/status")
      .then(async (r) => {
        if (!r.ok) return setAvailable(false);
        const s = (await r.json()) as { available: boolean; retention_days?: number; spend?: SpendState; paused?: boolean };
        setAvailable(s.available);
        if (s.retention_days) setRetention(s.retention_days);
        if (s.spend) setSpend(s.spend);
        setPaused(s.paused === true);
      })
      .catch(() => setAvailable(false));
    void loadList();
  }, [loadList]);

  const open = useCallback(
    async (id: string) => {
      if (busy) return;
      setNote(null);
      if (!id) {
        setActive(null);
        setTurns([]);
        return;
      }
      try {
        const r = await apiFetch(`/chat/sessions/${id}`);
        if (r.ok) {
          const d = (await r.json()) as SessionDetail;
          setActive(d.id);
          setTurns(turnsFrom(d.messages));
        } else if (r.status === 404) {
          setNote(t.ask.gone); // deleted meanwhile (for example by the retention rule)
          setActive(null);
          setTurns([]);
          void loadList();
        } else {
          setNote(t.ask.loadFailed);
        }
      } catch {
        setNote(t.ask.network);
      }
    },
    [busy, loadList, t],
  );

  const send = useCallback(
    async (message: string, context: PageContext | null) => {
      const q = message.trim();
      if (!q || busy) return;
      setTurns((p) => [...p, { role: "user", content: q }]);
      setBusy(true);
      setNote(null);
      try {
        const body: Record<string, unknown> = { message: q, session_id: active };
        if (context) body.context = { kind: context.kind, id: context.id, label: context.label };
        const res = await apiFetch("/chat", { method: "POST", body: JSON.stringify(body) });
        if (res.ok) {
          const reply = (await res.json()) as ChatReply;
          setActive(reply.session_id);
          setTurns((p) => [...p, { role: "assistant", content: reply.answer, reply }]);
          void loadList();
        } else {
          let error: string = t.ask.failed;
          if (res.status === 503) {
            const b = (await res.json().catch(() => null)) as { detail?: { code?: string } } | null;
            if (b?.detail?.code === "paused") {
              setPaused(true);
              error = t.ask.notAskedPaused;
            } else error = t.ask.notOn;
          } else if (res.status === 404) error = t.ask.gone;
          else if (res.status === 429) {
            const refused = spendRefusal(await res.json().catch(() => null));
            if (refused) {
              setSpend(refused); // the notice by the question box says which limit and when it resets
              error = t.ask.notAsked;
            }
          } else if (res.status === 409) {
            const b = (await res.json().catch(() => null)) as { detail?: { code?: string } } | null;
            error = b?.detail?.code === "conversation_full" ? t.ask.tooLong : t.ask.noData;
          }
          setTurns((p) => [...p, { role: "assistant", content: "", error }]);
        }
      } catch {
        setTurns((p) => [...p, { role: "assistant", content: "", error: t.ask.network }]);
      } finally {
        setBusy(false);
      }
    },
    [active, busy, loadList, t],
  );

  // A proposal's card after a confirm or a dismiss: its new state is kept with the turns, so it survives the chat body being drawn again.
  const updateAction = useCallback((a: ProposedAction) => setTurns((p) => withAction(p, a)), []);

  const remove = useCallback(async () => {
    if (!active || busy) return;
    try {
      const r = await apiFetch(`/chat/sessions/${active}`, { method: "DELETE" });
      if (r.ok || r.status === 404) {
        setActive(null);
        setTurns([]);
        await loadList();
      } else {
        setNote(t.ask.failed);
      }
    } catch {
      setNote(t.ask.network);
    }
  }, [active, busy, loadList, t]);

  return { turns, busy, available, retention, sessions, active, note, spend, paused, open, send, remove, updateAction };
}
