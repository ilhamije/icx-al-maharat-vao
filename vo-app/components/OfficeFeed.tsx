"use client";

import Link from "next/link";
import { Nums } from "@/components/Nums";
import { formatClock, type Activity } from "@/lib/activity";
import { eventText } from "@/lib/activityText";
import { fill } from "@/lib/findings";
import { formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { roomOf } from "@/lib/officeRooms";

const SHOWN = 6;

// The live feed of the Office (scope of work, S01): the newest events the system really recorded, newest first, each under the department it
// belongs to, with a bar in that wing's colour. An event of a piece in no room is listed under "System".
export function OfficeFeed({ data, canOpenActivity }: { data: Activity; canOpenActivity: boolean }) {
  const { t, lang } = useI18n();
  const f = t.office.feed;
  const events = data.events.slice(0, SHOWN); // the API sends them newest first
  return (
    <section className="card of-feed" aria-labelledby="of-feed-title">
      <div className="of-panel-head">
        <h2 id="of-feed-title">{f.title}</h2>
        {canOpenActivity && <Link className="link small" href="/activity">{f.all}</Link>}
      </div>
      {events.length === 0 ? (
        <p className="muted">{fill(f.empty, { hours: data.window_hours })}</p>
      ) : (
        <ol className="of-feed-list">
          {events.map((e) => {
            const room = roomOf(e.node);
            return (
              <li key={e.id} data-wing={room?.wing ?? "none"}>
                <span className="of-feed-dept">{room ? t.office.rooms.list[room.id].name : t.office.kind.system}</span>
                <span className="of-feed-text"><Nums text={eventText(e, t)} /></span>
                <time className="of-feed-time" dateTime={e.at} title={formatClock(e.at, lang)}>{formatRelative(e.at, lang)}</time>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
