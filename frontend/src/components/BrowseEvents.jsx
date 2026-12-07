// Every approved, upcoming event - so attendees can find any event, not only
// sessions that match their interests. Shown on Discover.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { eventsApi } from "../api/endpoints.js";
import { Icon, icons } from "./icons.jsx";
import { SectionTitle } from "./ui.jsx";

export default function BrowseEvents() {
  const [events, setEvents] = useState(null);
  useEffect(() => { eventsApi.list().then(setEvents).catch(() => setEvents([])); }, []);
  if (!events) return null;
  return (
    <section className="flex flex-col gap-4">
      <SectionTitle icon={icons.calendar} title={`Browse events (${events.length})`}
        subtitle="Every approved upcoming event - open one to see all of its sessions" />
      {events.length === 0 ? (
        <div className="rounded-xl border border-dashed border-line bg-white p-8 text-center text-sm text-muted">
          No events are published yet.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {events.map((e) => (
            <Link key={e.id} to={`/events/${e.id}`}
              className="flex flex-col gap-2 rounded-xl border border-line bg-white p-5 transition-colors hover:border-brand/50">
              <p className="text-xs font-semibold text-brand">{e.category || "Event"}</p>
              <h3 className="text-lg font-semibold leading-6 text-ink">{e.title}</h3>
              {e.organizer?.name && <p className="-mt-1 text-[13px] text-muted">by {e.organizer.name}</p>}
              <p className="flex items-center gap-1.5 text-[13px] text-muted">
                <Icon src={icons.clock} size={14} />{e.date_label}
                {e.days > 1 ? ` · ${e.days} days` : ""}
              </p>
              {e.venue && <p className="flex items-center gap-1.5 text-[13px] text-muted"><Icon src={icons.pin} size={14} />{e.venue.name}</p>}
              {e.description && <p className="line-clamp-2 text-[13px] text-muted">{e.description}</p>}
              <p className="flex items-center gap-1.5 text-[13px] text-muted">
                <Icon src={icons.users} size={14} />
                {e.attendees} attendee{e.attendees === 1 ? "" : "s"} · {e.registrations} / {e.capacity} seats taken
              </p>
              <p className="mt-auto pt-2 text-[13px] font-semibold text-brand">
                {e.session_count} open session{e.session_count === 1 ? "" : "s"} · View all →
              </p>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
