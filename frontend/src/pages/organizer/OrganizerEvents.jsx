// Organizer home: approval status, own events, create event.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { organizerApi } from "../../api/endpoints.js";
import { useAuth } from "../../auth/AuthContext.jsx";
import { Button, Card, ErrorBox, Field, Pill, Spinner, inputCls, useToast } from "../../components/ui.jsx";
import { TIMEZONES, formatInZone, fromZonedInput } from "../../utils/time.js";
import { useLiveRefresh } from "../../hooks/useLive.js";

export const STATUS_TONE = {
  published: "success", pending_review: "warning", rejected: "danger", draft: "neutral",
  removed: "danger", cancelled: "danger", completed: "brand",
};
export const STATUS_LABEL = {
  published: "approved · published", pending_review: "awaiting admin approval", rejected: "rejected by admin",
  draft: "draft (unpublished)", removed: "removed by admin", cancelled: "cancelled", completed: "completed",
};
export function StatusPill({ status }) {
  return <Pill tone={STATUS_TONE[status]}>{STATUS_LABEL[status] || status}</Pill>;
}
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Event dates are always shown in the event's own time zone. */
export const fmtDate = (iso, timeZone = "Asia/Dhaka") => formatInZone(iso, timeZone);

function ApprovalNotice({ status }) {
  const rejected = status === "rejected";
  return (
    <div className={`rounded-xl border px-6 py-5 ${rejected ? "border-danger/20 bg-danger-soft" : "border-warning/20 bg-warning-soft"}`}>
      <h2 className={`font-bold ${rejected ? "text-danger" : "text-warning"}`}>
        {rejected ? "Your organizer application was not approved" : "Your organizer account is awaiting approval"}
      </h2>
      <p className="mt-1 text-sm text-ink">
        {rejected
          ? "Contact the EventPass administrators for details."
          : "An administrator reviews new organizers. You can create events once you are approved."}
      </p>
    </div>
  );
}

const overlaps = (aStart, aEnd, bStart, bEnd) => new Date(aStart) < new Date(bEnd) && new Date(bStart) < new Date(aEnd);
const sameVenue = (a, b) => a && b && a.trim().toLowerCase() === b.trim().toLowerCase();

/** Every event holding dates on EventPass (approved or awaiting approval) + your own. */
function BookedCalendar({ calendar }) {
  if (!calendar) return null;
  const months = [];
  for (const e of calendar) {
    const key = new Date(e.starts_at).toLocaleDateString("en-GB", { timeZone: e.timezone, month: "long", year: "numeric" });
    const last = months[months.length - 1];
    if (last?.key === key) last.items.push(e); else months.push({ key, items: [e] });
  }
  return (
    <Card>
      <div className="border-b border-line px-6 py-4">
        <h2 className="font-bold">Booked dates on EventPass</h2>
        <p className="text-[13px] text-muted">Approved and pending events from all organizers, plus your own - pick dates that do not clash.</p>
      </div>
      {calendar.length === 0 && <p className="px-6 py-4 text-sm text-muted">No upcoming bookings - every date is free.</p>}
      {months.map((m) => (
        <div key={m.key} className="border-b border-line px-6 py-3 last:border-0">
          <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">{m.key}</p>
          <ul className="flex flex-col gap-2">
            {m.items.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span>
                  <span className="font-semibold text-ink">{e.title}</span>
                  <span className="text-muted"> · {fmtDate(e.starts_at, e.timezone)} – {fmtDate(e.ends_at, e.timezone)}
                    {e.venue ? ` · ${e.venue}` : ""}{e.is_mine ? " · yours" : ` · ${e.organizer}`}</span>
                </span>
                <StatusPill status={e.status} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </Card>
  );
}

function CreateEventForm({ calendar = [], onCreated, onCancel }) {
  const [form, setForm] = useState({ title: "", description: "", category: "festival", starts_at: "", ends_at: "",
    venue_name: "", venue_address: "", timezone: "Asia/Dhaka" });
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const startIso = form.starts_at && fromZonedInput(form.starts_at, form.timezone);
  const endIso = form.ends_at && fromZonedInput(form.ends_at, form.timezone);
  const clashes = startIso && endIso
    ? calendar.filter((c) => c.status !== "draft" && overlaps(startIso, endIso, c.starts_at, c.ends_at)) : [];

  const submit = async (e) => {
    e.preventDefault();
    try {
      onCreated(await organizerApi.createEvent({ ...form,
        starts_at: fromZonedInput(form.starts_at, form.timezone), ends_at: fromZonedInput(form.ends_at, form.timezone),
        venue_name: form.venue_name || null, venue_address: form.venue_address || null }));
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <Card className="p-6">
      <form onSubmit={submit} className="grid gap-4 md:grid-cols-2">
        <h2 className="text-lg font-bold md:col-span-2">New event</h2>
        <Field label="Title"><input className={inputCls} required value={form.title} onChange={set("title")} /></Field>
        <Field label="Category">
          <select className={inputCls} value={form.category} onChange={set("category")}>
            {["festival", "conference", "workshop", "seminar", "other"].map((c) => <option key={c}>{c}</option>)}
          </select>
        </Field>
        <Field label="Time zone" hint="All dates and times of this event use this zone">
          <select className={inputCls} value={form.timezone} onChange={set("timezone")}>
            {TIMEZONES.map((z) => <option key={z}>{z}</option>)}
          </select>
        </Field>
        <div />
        <Field label="Start date & time"><input className={inputCls} type="datetime-local" required value={form.starts_at} onChange={set("starts_at")} /></Field>
        <Field label="End date & time"><input className={inputCls} type="datetime-local" required value={form.ends_at} onChange={set("ends_at")} min={form.starts_at} /></Field>
        <Field label="Venue name"><input className={inputCls} value={form.venue_name} onChange={set("venue_name")} /></Field>
        <Field label="Venue address"><input className={inputCls} value={form.venue_address} onChange={set("venue_address")} /></Field>
        <div className="md:col-span-2">
          <Field label="Description">
            <textarea className={inputCls} rows={3} value={form.description} onChange={set("description")} />
          </Field>
        </div>
        {startIso && endIso && (
          <div className={`rounded-[10px] px-4 py-3 text-[13px] md:col-span-2 ${clashes.length ? "bg-warning-soft text-ink" : "bg-success-soft text-success"}`}>
            {clashes.length === 0 ? "These dates are free - no other event is booked at this time." : (
              <>
                <p className="font-semibold text-warning">These dates overlap with {clashes.length} booked event{clashes.length === 1 ? "" : "s"}:</p>
                <ul className="mt-1 list-disc pl-5">
                  {clashes.map((c) => (
                    <li key={c.id} className={sameVenue(c.venue, form.venue_name) ? "font-semibold text-danger" : ""}>
                      {c.title} · {fmtDate(c.starts_at, c.timezone)} – {fmtDate(c.ends_at, c.timezone)}{c.venue ? ` · ${c.venue}` : ""}
                      {sameVenue(c.venue, form.venue_name) ? " - same venue!" : ""}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
        <div className="md:col-span-2"><ErrorBox>{error}</ErrorBox></div>
        <div className="flex gap-3 md:col-span-2">
          <Button type="submit">Create draft</Button>
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        </div>
      </form>
    </Card>
  );
}

export default function OrganizerEvents() {
  const { user, refresh } = useAuth();
  const toast = useToast();
  const [events, setEvents] = useState(null);
  const [creating, setCreating] = useState(false);
  const [calendar, setCalendar] = useState(null);
  const [error, setError] = useState("");
  const approved = user.organizer_status === "approved";

  // Re-check approval each visit, so an organizer approved while logged in gets access at once.
  useEffect(() => { refresh(); }, [refresh]);

  const load = useCallback(() => {
    if (!approved) return;
    organizerApi.events().then(setEvents).catch((e) => setError(e.message));
    organizerApi.calendar().then(setCalendar).catch(() => setCalendar([]));
  }, [approved]);
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                    // registrations and approval states update live

  return (
    <div className="flex flex-col gap-7">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div className="flex flex-col gap-1.5">
          <p className="text-xs font-semibold text-brand">Organizer</p>
          <h1 className="text-[30px] font-bold leading-[38px] text-ink">My Events{events ? ` (${events.length})` : ""}</h1>
          <p className="text-[15px] text-muted">
            1. Create a draft · 2. Add rooms, sessions (with rooms) and gate staff · 3. Submit it for approval.
            Attendees see the event once an administrator approves it.
          </p>
        </div>
        {approved && !creating && <Button onClick={() => setCreating(true)}>New event</Button>}
      </div>

      {!approved && <ApprovalNotice status={user.organizer_status} />}
      {creating && (
        <CreateEventForm calendar={calendar || []} onCancel={() => setCreating(false)}
          onCreated={(ev) => {
            setEvents((list) => [ev, ...(list || [])]);
            setCreating(false);
            toast("Draft created - add rooms, sessions and gate staff, then submit it for approval");
          }} />
      )}
      <ErrorBox>{error}</ErrorBox>
      {approved && !events && <Spinner />}
      {events?.length === 0 && !creating && (
        <Card className="p-10 text-center text-sm text-muted">No events yet. Create your first event.</Card>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {events?.map((ev) => (
          <Link key={ev.id} to={`/organizer/events/${ev.id}`}
            className="flex flex-col gap-2 rounded-xl border border-line bg-white p-5 hover:border-brand/40">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold text-ink">{ev.title}</h2>
              <StatusPill status={ev.status} />
            </div>
            <p className="text-sm text-muted">{fmtDate(ev.starts_at, ev.timezone)} – {fmtDate(ev.ends_at, ev.timezone)} ({ev.timezone})</p>
            <p className="text-sm text-muted">
              {plural(ev.session_count, "session")} · {plural(ev.registration_count, "registration")}{ev.venue ? ` · ${ev.venue.name}` : ""}
            </p>
            {ev.status === "pending_review" && <p className="text-sm text-warning">Waiting for an administrator to approve it. Attendees cannot see it yet.</p>}
            {ev.status === "draft" && !ev.readiness?.ready && (
              <p className="text-sm text-muted">Draft · still needed: {ev.readiness?.missing.join("; ")}</p>
            )}
            {ev.status === "draft" && ev.readiness?.ready && <p className="text-sm text-success">Ready - open it and submit for approval.</p>}
            {ev.moderation_note && <p className="text-sm text-danger">{ev.status === "rejected" ? "Rejected" : "Removed"}: {ev.moderation_note}</p>}
          </Link>
        ))}
      </div>
      {approved && events && (
        <p className="text-[13px] text-muted">
          This page lists only the events you organize. Events by other organizers appear in the calendar below
          (and attendees see every approved event, plus all of its sessions).
        </p>
      )}
      {approved && <BookedCalendar calendar={calendar} />}
    </div>
  );
}
