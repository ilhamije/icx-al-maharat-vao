"use client";

import { useEffect, useRef, useState } from "react";
import type { RoleKey } from "@/lib/admin";
import { useI18n } from "@/lib/i18n/provider";
import { call, matchPeople, type Contact, type Conversation, type Kind } from "@/lib/messenger";

function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} className="dialog" onClose={onClose} aria-label={title}>
      <h2>{title}</h2>
      {children}
    </dialog>
  );
}

// The people of the office, searched by name. With onOpen a click is the choice; otherwise people are ticked.
function People({ without, chosen, onToggle, onOpen }: { without: string[]; chosen?: string[]; onToggle?: (id: string) => void; onOpen?: (id: string) => void }) {
  const { t } = useI18n();
  const f = t.messenger.form;
  const [people, setPeople] = useState<Contact[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [q, setQ] = useState("");
  useEffect(() => { call<Contact[]>("/people").then(setPeople).catch(() => setFailed(true)); }, []);
  if (failed) return <p className="error" role="alert">{t.messenger.actionFailed}</p>;
  if (!people) return <p className="muted">{t.messenger.loading}</p>;
  const shown = matchPeople(people.filter((p) => !without.includes(p.id)), q);
  const label = (p: Contact) => <><span dir="auto">{p.name}</span><small className="muted">{t.roles[p.role as RoleKey] ?? p.role}</small></>;
  return (
    <fieldset className="mg-picker">
      <legend>{f.people}</legend>
      <input type="search" value={q} placeholder={f.search} aria-label={f.search} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }} />
      {shown.length === 0 && <p className="muted small">{f.noPeople}</p>}
      <ul>
        {shown.map((p) => (
          <li key={p.id}>
            {onOpen ? <button type="button" className="mg-person" onClick={() => onOpen(p.id)}>{label(p)}</button>
              : <label className="mg-person"><input type="checkbox" checked={chosen?.includes(p.id) ?? false} onChange={() => onToggle?.(p.id)} />{label(p)}</label>}
          </li>
        ))}
      </ul>
    </fieldset>
  );
}

const toggle = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

function Buttons({ label, disabled, onClose }: { label: string; disabled: boolean; onClose: () => void }) {
  const { t } = useI18n();
  return (
    <div className="dialog-actions">
      <button type="submit" className="btn" disabled={disabled}>{label}</button>
      <button type="button" className="btn btn-quiet" onClick={onClose}>{t.messenger.cancel}</button>
    </div>
  );
}

function NameAndTopic({ name, topic, setName, setTopic }: { name: string; topic: string; setName: (v: string) => void; setTopic: (v: string) => void }) {
  const f = useI18n().t.messenger.form;
  return (
    <>
      <label className="field"><span>{f.name}</span><input required maxLength={80} dir="auto" value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label className="field"><span>{f.topic}</span><input maxLength={250} dir="auto" value={topic} onChange={(e) => setTopic(e.target.value)} /></label>
    </>
  );
}

// Runs one save at a time; a failed one keeps the dialog open with a message.
function useSave() {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const save = async (work: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    try { await work(); } catch { setFailed(true); setBusy(false); }
  };
  return { busy, failed, save };
}

export function NewConversation({ meId, mayCreateChannel, onClose, onMade }: { meId: string; mayCreateChannel: boolean; onClose: () => void; onMade: (c: Conversation) => void }) {
  const { t } = useI18n();
  const m = t.messenger;
  const [kind, setKind] = useState<Kind>("direct");
  const [name, setName] = useState("");
  const [topic, setTopic] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const { busy, failed, save } = useSave();
  const kinds: Kind[] = mayCreateChannel ? ["direct", "group", "channel"] : ["direct", "group"];
  return (
    <Dialog title={m.form.title} onClose={onClose}>
      <div className="chips" role="group" aria-label={m.form.kind}>
        {kinds.map((k) => <button key={k} type="button" className="chip" aria-pressed={kind === k} onClick={() => setKind(k)}>{m.form.kinds[k]}</button>)}
      </div>
      <p className="muted small mg-kind">{m.form.help[kind]}</p>
      {failed && <p className="error" role="alert">{m.actionFailed}</p>}
      {kind === "direct" ? (
        <>
          <People without={[meId]} onOpen={(user_id) => void save(async () => onMade(await call<Conversation>("/direct", "POST", { user_id })))} />
          <div className="dialog-actions"><button type="button" className="btn btn-quiet" onClick={onClose}>{m.cancel}</button></div>
        </>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void save(async () => onMade(await call<Conversation>("/conversations", "POST", { kind, name, topic, member_ids: chosen }))); }}>
          <NameAndTopic {...{ name, topic, setName, setTopic }} />
          <People without={[meId]} chosen={chosen} onToggle={(id) => setChosen((l) => toggle(l, id))} />
          <Buttons label={m.form.create} disabled={busy || !name.trim()} onClose={onClose} />
        </form>
      )}
    </Dialog>
  );
}

export function AddPeople({ conversation, there, onClose, onDone }: { conversation: Conversation; there: string[]; onClose: () => void; onDone: () => void }) {
  const m = useI18n().t.messenger;
  const [chosen, setChosen] = useState<string[]>([]);
  const { busy, failed, save } = useSave();
  return (
    <Dialog title={m.addPeople} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); void save(async () => { await call(`/conversations/${conversation.id}/members`, "POST", { user_ids: chosen }); onDone(); }); }}>
        <p className="muted small">{m.addNote}</p>
        {failed && <p className="error" role="alert">{m.actionFailed}</p>}
        <People without={there} chosen={chosen} onToggle={(id) => setChosen((l) => toggle(l, id))} />
        <Buttons label={m.add} disabled={busy || chosen.length === 0} onClose={onClose} />
      </form>
    </Dialog>
  );
}

export function RenameConversation({ conversation: c, onClose, onDone }: { conversation: Conversation; onClose: () => void; onDone: () => void }) {
  const m = useI18n().t.messenger;
  const [name, setName] = useState(c.name ?? "");
  const [topic, setTopic] = useState(c.topic ?? "");
  const { busy, failed, save } = useSave();
  return (
    <Dialog title={m.rename} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); void save(async () => { await call(`/conversations/${c.id}`, "PATCH", { name, topic }); onDone(); }); }}>
        {failed && <p className="error" role="alert">{m.actionFailed}</p>}
        <NameAndTopic {...{ name, topic, setName, setTopic }} />
        <Buttons label={m.save} disabled={busy || !name.trim()} onClose={onClose} />
      </form>
    </Dialog>
  );
}
