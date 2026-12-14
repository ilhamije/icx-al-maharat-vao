"use client";

import { useState } from "react";
import { Drawer } from "@/components/Drawer";
import { Icon } from "@/components/Icon";
import { Nums } from "@/components/Nums";
import { StatusMark } from "@/components/OfficeStatus";
import { formatClock, type Activity } from "@/lib/activity";
import { eventText } from "@/lib/activityText";
import { fill } from "@/lib/findings";
import { formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { eventsOf } from "@/lib/officeState";
import { roomCards, WINGS, type RoomId } from "@/lib/officeRooms";

// The floor (scope of work, S01): the 19 departments in their five wings, each a tile with its icon in its wing's colour, its name, one status
// line and a status dot. A room is lit only by real pieces of the system (see officeRooms.ts); the others are drawn dashed and say "Planned". Opening a room shows what it is for and, when it has any, the pieces that work today and
// their recent events. Nothing in a room is made up.
export function OfficeRooms({ data }: { data: Activity }) {
  const { t, lang } = useI18n();
  const r = t.office.rooms;
  const [selected, setSelected] = useState<RoomId | null>(null);
  const rooms = roomCards(data.nodes);
  const working = rooms.filter((x) => x.status !== "planned").length;
  const chosen = selected ? rooms.find((x) => x.id === selected) ?? null : null;
  const pieceName = (key: string) => (t.activity.nodes as Record<string, string>)[key] ?? key;

  return (
    <section className="of-floor" aria-label={r.title}>
      <div className="of-panel-head">
        <div>
          <h2>{r.title}</h2>
          <p className="muted small">{r.sub}</p>
        </div>
        <span className="muted small"><Nums text={fill(r.builtCount, { built: working, total: rooms.length })} /></span>
      </div>

      {WINGS.map((w) => (
        <div key={w} className="of-wing" data-wing={w}>
          <h3 className="of-wing-title eyebrow">{r.wings[w]}</h3>
          <div className="of-rooms">
            {rooms.filter((x) => x.wing === w).map((x) => {
              const words = r.list[x.id];
              const state = t.office.agentsPanel.status[x.status];
              return (
                <button
                  type="button"
                  key={x.id}
                  className={`of-room of-room-${x.status}`}
                  onClick={() => setSelected(x.id)}
                  aria-label={`${r.open}: ${words.name}, ${state}`}
                  title={words.sub}
                >
                  <span className="of-room-icon" aria-hidden="true"><Icon name={x.icon} size={18} /></span>
                  <span className="of-room-text">
                    <span className="of-room-name">{words.name}</span>
                    <span className="of-room-sub">
                      {x.status !== "planned" && x.lastAt
                        ? <Nums text={fill(r.tileLast, { state, time: formatRelative(x.lastAt, lang) })} />
                        : state}
                    </span>
                  </span>
                  <span className={`of-dot of-dot-${x.status}`} aria-hidden="true" />
                </button>
              );
            })}
          </div>
        </div>
      ))}

      {chosen && (
        <Drawer title={r.drawerTitle} onClose={() => setSelected(null)}>
          <div className="of-drawer-profile" data-wing={chosen.wing}>
            <span className="of-room-icon" aria-hidden="true"><Icon name={chosen.icon} size={20} /></span>
            <h3>{r.list[chosen.id].name}</h3>
            <p className="muted small">{r.wings[chosen.wing]} · {r.list[chosen.id].sub}</p>
            <StatusMark status={chosen.status} />
          </div>
          <h4>{r.charter}</h4>
          <p>{r.list[chosen.id].charter}</p>
          <h4>{r.pieces}</h4>
          {chosen.built.length === 0 ? (
            <p className="muted">{r.noPieces} {r.plannedNote}</p>
          ) : (
            <>
              <ul className="plain">
                {chosen.built.map((k) => {
                  const n = data.nodes.find((x) => x.key === k);
                  return (
                    <li key={k}>
                      <strong>{pieceName(k)}</strong>{" "}
                      <span className="muted small">
                        {n?.last_at
                          ? <Nums text={fill(t.office.agentsPanel.lastEvent, { time: formatClock(n.last_at, lang) })} />
                          : fill(t.office.agentsPanel.noEvent, { hours: data.window_hours })}
                      </span>
                    </li>
                  );
                })}
              </ul>
              <h4>{t.office.drawer.recent}</h4>
              <p className="muted small">{t.office.drawer.recentNote}</p>
              {(() => {
                const events = chosen.built.flatMap((k) => eventsOf(data.events, k)).sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, 10);
                return events.length === 0 ? (
                  <p className="muted">{t.office.drawer.recentNone}</p>
                ) : (
                  <ol className="of-history">
                    {events.map((e) => (
                      <li key={e.id}>
                        <span><Nums text={eventText(e, t)} /></span>
                        <span className="muted small"><Nums text={formatClock(e.at, lang)} /></span>
                      </li>
                    ))}
                  </ol>
                );
              })()}
            </>
          )}
        </Drawer>
      )}
    </section>
  );
}
