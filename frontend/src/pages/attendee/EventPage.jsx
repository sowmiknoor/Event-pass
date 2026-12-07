// One approved event with ALL its sessions, grouped by day. Attendees can open
// details, register and add sessions to their schedule (Features 1 + 2).
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { eventsApi } from "../../api/endpoints.js";
import { useAuth } from "../../auth/AuthContext.jsx";
import EventCard from "../../components/EventCard.jsx";
import SessionDetailsModal from "../../components/feature1/SessionDetailsModal.jsx";
import { Icon, icons } from "../../components/icons.jsx";
import { Button, ErrorBox, Spinner } from "../../components/ui.jsx";
import useSessionActions from "../../hooks/useSessionActions.js";
import { useLiveRefresh } from "../../hooks/useLive.js";

export default function EventPage() {
  const { eventId } = useParams();
  const { user } = useAuth();
  const actions = useSessionActions(user.id);
  const [event, setEvent] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [details, setDetails] = useState(null);
  const [notices, setNotices] = useState([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    Promise.all([eventsApi.get(eventId), eventsApi.sessions(eventId)])
      .then(([e, s]) => { setEvent(e); setSessions(s); })
      .catch((e) => setError(e.message));
    eventsApi.announcements(eventId).then(setNotices).catch(() => setNotices([]));
  }, [eventId]);
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                    // real time: seats, registrations and notices stay current

  if (error) return <ErrorBox>{error === "Event not found" ? "This event is not available." : error}</ErrorBox>;
  if (!event) return <Spinner />;

  const days = [];
  for (const s of sessions) {
    const last = days[days.length - 1];
    if (last && last.day === s.day) last.items.push(s);
    else days.push({ day: s.day, label: s.date_label, items: [s] });
  }

  return (
    <div className="flex flex-col gap-7">
      <Link to="/discover" className="text-sm font-semibold text-brand">← Discover</Link>
      <div className="flex flex-col gap-2">
        <p className="text-xs font-semibold text-brand">{event.category || "Event"}</p>
        <h1 className="text-[30px] font-bold leading-[38px] text-ink">{event.title}</h1>
        {event.organizer?.name && <p className="-mt-1 text-sm text-muted">Organized by <b className="text-ink">{event.organizer.name}</b></p>}
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[15px] text-muted">
          <span className="flex items-center gap-1.5"><Icon src={icons.clockLg} size={15} />{event.date_label}</span>
          {event.venue && <span className="flex items-center gap-1.5"><Icon src={icons.pinLg} size={15} />{event.venue.name}</span>}
          <span>{event.session_count} open session{event.session_count === 1 ? "" : "s"}</span>
        </p>
        {event.venue?.address && <p className="text-sm text-muted">{event.venue.address}</p>}
        <div className="mt-2 flex flex-wrap gap-3">
          {[["Attendees registered", event.attendees], ["Session registrations", event.registrations],
            ["Seats taken", `${event.registrations} / ${event.capacity}`]].map(([label, value]) => (
            <div key={label} className="rounded-[10px] border border-line bg-white px-4 py-2.5">
              <p className="text-xs text-muted">{label}</p>
              <p className="text-lg font-bold text-ink">{value}</p>
            </div>
          ))}
        </div>
        {event.description && <p className="max-w-3xl text-sm text-ink">{event.description}</p>}
      </div>

      {notices.length > 0 && (
        <section className="flex flex-col gap-2 rounded-xl border border-brand-tint bg-brand-soft px-5 py-4">
          <h2 className="text-sm font-bold text-ink">Announcements from the organizer</h2>
          {notices.map((n) => (
            <div key={n.id} className="text-sm">
              <p className="font-semibold text-ink">{n.title}</p>
              <p className="text-muted">{n.body}</p>
              <p className="text-xs text-muted">{new Date(n.created_at).toLocaleString()}</p>
            </div>
          ))}
        </section>
      )}

      {sessions.length === 0 && (
        <div className="rounded-xl border border-dashed border-line bg-white p-10 text-center text-sm text-muted">
          The organizer has not added any open sessions yet.
        </div>
      )}
      {days.map((d) => (
        <section key={d.day} className="flex flex-col gap-4">
          <h2 className="text-lg font-bold text-ink">Day {d.day} · {d.label}</h2>
          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
            {d.items.map((s) => (
              <div key={s.session_id} className="flex flex-col gap-2">
                <EventCard showEvent={false} session={actions.withLive(s)} badge={s.is_featured ? "Featured" : null}
                  highlight={s.speakers.length ? `Speaker: ${s.speakers.join(", ")}` : null}
                  registered={actions.registered.has(s.session_id)}
                  onRegister={() => actions.register(s)} onOpen={() => setDetails(s)} />
                <Button variant="secondary" size="sm" icon={icons.calendar} disabled={actions.scheduled.has(s.session_id)}
                  onClick={() => actions.schedule(s)}>
                  {actions.scheduled.has(s.session_id) ? "In Your Schedule" : "Add to Schedule"}
                </Button>
              </div>
            ))}
          </div>
        </section>
      ))}

      {details && (
        <SessionDetailsModal attendeeId={user.id} session={actions.withLive(details)}
          registered={actions.registered.has(details.session_id)} scheduled={actions.scheduled.has(details.session_id)}
          onRegister={() => actions.register(details)} onUnregister={() => actions.unregister(details)}
          onSchedule={() => actions.schedule(details)} onClose={() => setDetails(null)} />
      )}
    </div>
  );
}
