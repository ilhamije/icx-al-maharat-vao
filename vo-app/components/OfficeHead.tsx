"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Nums } from "@/components/Nums";
import { useAuth } from "@/lib/auth";
import { useAskOffice } from "@/lib/chatDock";
import { fill } from "@/lib/findings";
import { formatDate } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { dayPart, firstName } from "@/lib/officeRooms";
import { countText } from "@/lib/plural";

// The top of the Office (scope of work, screen S01): a greeting with how many things need this person, and the command bar. The command bar is
// the front door of the office: what is typed here goes to the chat pane and is asked there. Today the chat answers money questions from the
// Odoo books; the line under the bar says so, and says that missions, voice and meetings are planned (nothing here pretends to do them).
export function OfficeHead({ needs, status }: { needs: number | null; status?: ReactNode }) {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const ask = useAskOffice();
  const c = t.office.command;
  const [text, setText] = useState("");
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    setNow(new Date()); // read in the browser: the server's clock and zone are not the viewer's
    const id = setInterval(() => setNow(new Date()), 10 * 60 * 1000);
    return () => clearInterval(id);
  }, []);

  const name = me ? firstName(me.full_name, me.email) : "";
  const hello = now ? fill(t.office.greeting[dayPart(now)], { name }) : " ";

  return (
    <section className="of-head" aria-label={c.label}>
      <div className="of-hello">
        <h2 dir="auto">{hello}</h2>
        <p className="of-hello-sub">
          {now && <Nums text={formatDate(now.toISOString(), lang)} />}
          {now && needs !== null && " · "}
          {needs !== null && <Nums text={countText(t.office.needs, needs, lang)} />}
        </p>
      </div>
      <form
        className="of-command"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          if (!text.trim()) return;
          ask(text);
          setText("");
        }}
      >
        <label className="sr-only" htmlFor="of-command-input">{c.label}</label>
        <input
          id="of-command-input"
          type="text"
          value={text}
          maxLength={2000}
          dir="auto"
          autoComplete="off"
          placeholder={c.placeholder}
          onChange={(e) => setText(e.target.value)}
        />
        <kbd className="of-kbd" aria-hidden="true">{c.shortcut}</kbd>
        <button className="btn" type="submit" disabled={!text.trim()}>{c.send}</button>
      </form>
      <p className="of-command-scope">{c.scope}</p>
      {status && <div className="of-head-status">{status}</div>}
    </section>
  );
}
