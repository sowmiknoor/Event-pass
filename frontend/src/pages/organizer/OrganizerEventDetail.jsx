// One event: details, sessions (date/time, room, speakers, interest tags for
// Feature 1), rooms, gate staff, publishing.
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { interestsApi, organizerApi } from "../../api/endpoints.js";
import InterestChip from "../../components/InterestChip.jsx";
import { Button, Card, CloseButton, ErrorBox, Field, Modal, Pill, Spinner, inputCls, useToast } from "../../components/ui.jsx";
import { fromZonedInput, toZonedInput } from "../../utils/time.js";
import { StatusPill, fmtDate } from "./OrganizerEvents.jsx";
import { useLiveRefresh } from "../../hooks/useLive.js";

const TYPES = ["Talk", "Workshop", "Competition", "Showcase", "Keynote", "Ceremony", "Panel"];


function ModalHeader({ eyebrow, title, onClose }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="flex flex-col gap-1.5">
        <p className="text-xs font-semibold text-brand">{eyebrow}</p>
        <h2 className="text-[22px] font-bold leading-7 text-ink">{title}</h2>
      </div>
      <CloseButton onClick={onClose} />
    </div>
  );
}

// ---------- room availability (free / booked slots) ----------
function useAvailability(eventId, date, refreshKey = 0) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!date) { setData(null); return; }
    setError("");
    organizerApi.availability(eventId, date).then(setData).catch((e) => { setData(null); setError(e.message); });
  }, [eventId, date, refreshKey]);
  return { data, error };
}

/** Inside the session form: the chosen room's bookings that day; click a free slot to use it. */
function RoomSlots({ event, date, roomId, editingId, onPick }) {
  const { data, error } = useAvailability(event.id, date);
  if (!date || !roomId) {
    return <p className="text-xs text-muted">Pick a date and a room to see when the room is free.</p>;
  }
  if (error) return <p className="text-xs text-danger">{error}</p>;
  const room = data?.rooms.find((r) => String(r.room_id) === String(roomId));
  if (!room) return <p className="text-xs text-muted">Loading room schedule…</p>;
  return (
    <div className="flex flex-col gap-2 rounded-[10px] border border-line bg-canvas p-3 text-[13px]">
      <p className="font-semibold text-ink">{room.name} on {date} <span className="font-normal text-muted">(event hours that day: {data.window.label})</span></p>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted">Booked:</span>
        {room.booked.length === 0 && <span className="text-muted">nothing yet</span>}
        {room.booked.map((b) => (
          <span key={b.session_id} className="rounded-full bg-danger-soft px-2.5 py-1 text-xs font-medium text-danger">
            {b.label} · {b.title}{b.session_id === editingId ? " (this session)" : ""}
          </span>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted">Free:</span>
        {room.free.length === 0 && <span className="text-danger">no free time this day</span>}
        {room.free.map((f) => (
          <button key={f.starts_at} type="button" onClick={() => onPick(f)} title="Use this slot"
            className="rounded-full border border-success/40 bg-success-soft px-2.5 py-1 text-xs font-semibold text-success hover:bg-white">
            {f.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Whole-event view: every room, booked vs free, for a chosen day. */
function AvailabilityPanel({ event, refreshKey }) {
  const tz = event.timezone;
  const first = toZonedInput(event.starts_at, tz).slice(0, 10);
  const [date, setDate] = useState(first);
  const { data, error } = useAvailability(event.id, date, refreshKey);
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-6 py-4">
        <div>
          <h2 className="font-bold">Room availability</h2>
          <p className="text-[13px] text-muted">Booked and free time per room - schedule sessions without clashes.</p>
        </div>
        <select className={`${inputCls} !w-48`} value={date} onChange={(e) => setDate(e.target.value)} aria-label="Day">
          {(data?.days || [first]).map((d, i) => <option key={d} value={d}>Day {i + 1} · {d}</option>)}
        </select>
      </div>
      {error && <p className="px-6 py-4 text-sm text-danger">{error}</p>}
      {data && data.rooms.length === 0 && <p className="px-6 py-4 text-sm text-muted">Add a room to see its availability.</p>}
      {data?.rooms.map((r) => (
        <div key={r.room_id} className="flex flex-col gap-1.5 border-b border-line px-6 py-3 text-[13px] last:border-0">
          <p className="font-semibold text-ink">{r.name} <span className="font-normal text-muted">· {r.capacity} seats</span></p>
          <div className="flex flex-wrap gap-1.5">
            {r.booked.map((b) => (
              <span key={b.session_id} className="rounded-full bg-danger-soft px-2.5 py-1 text-xs text-danger">Booked {b.label} · {b.title}</span>
            ))}
            {r.free.map((f) => (
              <span key={f.starts_at} className="rounded-full bg-success-soft px-2.5 py-1 text-xs text-success">Free {f.label}</span>
            ))}
          </div>
        </div>
      ))}
    </Card>
  );
}

// ---------- readiness checklist ----------
function SubmitChecklist({ event, onSubmit }) {
  const r = event.readiness;
  const items = [
    [r.rooms > 0, `Rooms added (${r.rooms})`],
    [r.sessions > 0, `Sessions added (${r.sessions})`],
    [r.sessions > 0 && r.sessions_without_room.length === 0,
      r.sessions_without_room.length ? `Every session has a room - missing: ${r.sessions_without_room.join(", ")}` : "Every session has a room"],
    [r.staff > 0, `Gate staff assigned (${r.staff})`],
  ];
  return (
    <Card className="flex flex-col gap-3 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-bold text-ink">Before you submit for approval</h2>
          <p className="text-[13px] text-muted">The administrator reviews the full plan: rooms, sessions and gate staff.</p>
        </div>
        <Button onClick={onSubmit} disabled={!r.ready}>
          {event.status === "rejected" ? "Resubmit for approval" : "Submit for approval"}
        </Button>
      </div>
      <ul className="grid gap-1.5 text-sm sm:grid-cols-2">
        {items.map(([ok, label]) => (
          <li key={label} className={`flex items-center gap-2 ${ok ? "text-success" : "text-danger"}`}>
            <span className="font-bold">{ok ? "✓" : "✗"}</span>{label}
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ---------- add / edit session ----------
function SessionEditor({ event, rooms, session, onClose, onSaved }) {
  const editing = Boolean(session);
  const tz = event.timezone;
  const toLocalInput = (iso) => toZonedInput(iso, tz);
  const [groups, setGroups] = useState([]);
  const [form, setForm] = useState(() => ({
    title: session?.title || "",
    description: session?.description || "",
    session_type: session?.type || "Talk",
    category: session?.category || "",
    starts_at: toLocalInput(session?.starts_at || event.starts_at),
    ends_at: toLocalInput(session?.ends_at || ""),
    room_id: session ? String(rooms.find((r) => r.name === session.room)?.id || "") : "",
    capacity: session ? String(session.capacity) : "",
    is_featured: session?.is_featured || false,
    speakers: session?.speakers.join(", ") || "",
  }));
  const [tags, setTags] = useState(new Set());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    interestsApi.all().then((r) => {
      setGroups(r.groups);
      if (session) {
        const byName = Object.fromEntries(r.groups.flatMap((g) => g.interests).map((i) => [i.name, i.id]));
        setTags(new Set(session.tags.map((t) => byName[t]).filter(Boolean)));
      }
    });
  }, [session]);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const toggle = (id) => setTags((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const room = rooms.find((r) => String(r.id) === form.room_id);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    const body = {
      title: form.title, description: form.description || null, session_type: form.session_type,
      category: form.category || null,
      starts_at: fromZonedInput(form.starts_at, tz), ends_at: fromZonedInput(form.ends_at, tz),
      is_featured: form.is_featured, interest_ids: [...tags],
      speaker_names: form.speakers.split(",").map((x) => x.trim()).filter(Boolean),
      ...(form.room_id && { room_id: Number(form.room_id) }),
      ...(form.capacity && { capacity: Number(form.capacity) }),
    };
    try {
      const saved = editing
        ? await organizerApi.updateSession(session.session_id, body)
        : await organizerApi.createSession(event.id, body);
      onSaved(saved, editing);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <Modal onClose={onClose} width="max-w-[820px]">
      <form onSubmit={submit} className="flex flex-col gap-5 px-8 py-7">
        <ModalHeader eyebrow={event.title} title={editing ? `Edit “${session.title}”` : "Add session"} onClose={onClose} />

        <div className="grid gap-4 md:grid-cols-3">
          <div className="md:col-span-2">
            <Field label="Session title">
              <input className={inputCls} required minLength={3} value={form.title} onChange={set("title")} />
            </Field>
          </div>
          <Field label="Type">
            <select className={inputCls} value={form.session_type} onChange={set("session_type")}>
              {TYPES.map((t) => <option key={t}>{t}</option>)}
            </select>
          </Field>

          <Field label={`Start date & time (${tz})`}>
            <input className={inputCls} type="datetime-local" required value={form.starts_at} onChange={set("starts_at")}
              min={toLocalInput(event.starts_at)} max={toLocalInput(event.ends_at)} />
          </Field>
          <Field label={`End date & time (${tz})`}>
            <input className={inputCls} type="datetime-local" required value={form.ends_at} onChange={set("ends_at")}
              min={form.starts_at || toLocalInput(event.starts_at)} max={toLocalInput(event.ends_at)} />
          </Field>
          <Field label="Room">
            <select className={inputCls} value={form.room_id} onChange={set("room_id")}>
              <option value="">{editing && session.room ? "Keep current room" : "Choose a room"}</option>
              {rooms.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.capacity} seats)</option>)}
            </select>
          </Field>
          <div className="md:col-span-3">
            <RoomSlots event={event} date={form.starts_at.slice(0, 10)} editingId={session?.session_id}
              roomId={form.room_id || (editing ? rooms.find((r) => r.name === session.room)?.id : "")}
              onPick={(slot) => {
                const start = toLocalInput(slot.starts_at);
                const oneHour = new Date(new Date(slot.starts_at).getTime() + 3600_000).toISOString();
                const end = toLocalInput(new Date(oneHour) < new Date(slot.ends_at) ? oneHour : slot.ends_at);
                setForm((f) => ({ ...f, starts_at: start, ends_at: end }));
              }} />
          </div>

          <Field label="Speaker name(s)" hint="Separate several speakers with commas">
            <input className={inputCls} value={form.speakers} onChange={set("speakers")} placeholder="e.g. Dr. Farhana Rahman" />
          </Field>
          <Field label="Capacity" hint={room ? `Room holds ${room.capacity}; leave empty to use that` : "Required if no room is chosen"}>
            <input className={inputCls} type="number" min="1" max={room?.capacity} value={form.capacity} onChange={set("capacity")} />
          </Field>
          <Field label="Category" hint="Interest group used for match scoring">
            <select className={inputCls} value={form.category} onChange={set("category")}>
              <option value="">-</option>
              {groups.map((g) => <option key={g.group}>{g.group}</option>)}
            </select>
          </Field>

          <div className="md:col-span-3">
            <Field label="Description">
              <textarea className={inputCls} rows={3} value={form.description} onChange={set("description")}
                placeholder="What attendees will learn or do" />
            </Field>
          </div>
        </div>

        <div className="flex flex-col gap-2">
          <p className="text-[13px] font-medium text-ink">
            Interest tags <span className="font-normal text-muted">- attendees with these interests get this session recommended</span>
          </p>
          {groups.map((g) => (
            <div key={g.group} className="flex flex-wrap items-center gap-2">
              <span className="w-36 text-xs font-semibold text-muted">{g.group}</span>
              {g.interests.map((i) => (
                <InterestChip key={i.id} label={i.name} selected={tags.has(i.id)} onClick={() => toggle(i.id)} />
              ))}
            </div>
          ))}
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.is_featured} onChange={set("is_featured")} />
          Feature this session in “Featured Sessions” on Discover
        </label>
        <ErrorBox>{error}</ErrorBox>
        <div className="flex justify-end gap-3 border-t border-line pt-4">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" disabled={busy}>{busy ? "Saving…" : editing ? "Save changes" : "Add session"}</Button>
        </div>
      </form>
    </Modal>
  );
}

// ---------- edit event details ----------
function EventEditor({ event, onClose, onSaved }) {
  const tz = event.timezone;
  const toLocalInput = (iso) => toZonedInput(iso, tz);
  const [form, setForm] = useState({
    title: event.title, description: event.description || "", category: event.category || "festival",
    starts_at: toLocalInput(event.starts_at), ends_at: toLocalInput(event.ends_at),
  });
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      onSaved(await organizerApi.updateEvent(event.id, {
        ...form, description: form.description || null,
        starts_at: fromZonedInput(form.starts_at, tz), ends_at: fromZonedInput(form.ends_at, tz),
      }));
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <Modal onClose={onClose} width="max-w-[640px]">
      <form onSubmit={submit} className="flex flex-col gap-4 px-8 py-7">
        <ModalHeader eyebrow="Event details" title="Edit event" onClose={onClose} />
        <Field label="Event name"><input className={inputCls} required minLength={3} value={form.title} onChange={set("title")} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={`Start (${tz})`}><input className={inputCls} type="datetime-local" required value={form.starts_at} onChange={set("starts_at")} /></Field>
          <Field label={`End (${tz})`}><input className={inputCls} type="datetime-local" required value={form.ends_at} onChange={set("ends_at")} /></Field>
        </div>
        <Field label="Category">
          <select className={inputCls} value={form.category} onChange={set("category")}>
            {["festival", "conference", "workshop", "seminar", "other"].map((c) => <option key={c}>{c}</option>)}
          </select>
        </Field>
        <Field label="Description"><textarea className={inputCls} rows={3} value={form.description} onChange={set("description")} /></Field>
        <ErrorBox>{error}</ErrorBox>
        <div className="flex justify-end gap-3 border-t border-line pt-4">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit">Save changes</Button>
        </div>
      </form>
    </Modal>
  );
}

// ---------- rooms ----------
function Rooms({ eventId, rooms, locked, onAdded }) {
  const [form, setForm] = useState({ name: "", capacity: "" });
  const [error, setError] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      onAdded(await organizerApi.createRoom(eventId, { name: form.name, capacity: Number(form.capacity) }));
      setForm({ name: "", capacity: "" });
    } catch (err) { setError(err.message); }
  };
  return (
    <Card>
      <h2 className="border-b border-line px-6 py-4 font-bold">Rooms</h2>
      <ul className="divide-y divide-line">
        {rooms.map((r) => (
          <li key={r.id} className="flex justify-between px-6 py-3 text-sm"><span>{r.name}</span><span className="text-muted">{r.capacity} seats</span></li>
        ))}
        {rooms.length === 0 && <li className="px-6 py-3 text-sm text-muted">No rooms yet. Add rooms before sessions.</li>}
      </ul>
      {!locked && <form onSubmit={submit} className="flex flex-col gap-3 border-t border-line p-6">
        <div className="grid grid-cols-[1fr_110px] gap-3">
          <input className={inputCls} placeholder="Room name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input className={inputCls} placeholder="Capacity" type="number" min="1" required value={form.capacity}
            onChange={(e) => setForm({ ...form, capacity: e.target.value })} />
        </div>
        <ErrorBox>{error}</ErrorBox>
        <Button type="submit" variant="secondary" size="sm" className="self-start">Add room</Button>
      </form>}
    </Card>
  );
}

// ---------- gate staff ----------
function Staff({ eventId, locked, onChanged }) {
  const toast = useToast();
  const [staff, setStaff] = useState([]);
  const [form, setForm] = useState({ name: "", email: "", password: "", duty: "" });
  const [error, setError] = useState("");
  useEffect(() => { organizerApi.staff(eventId).then(setStaff).catch(() => {}); }, [eventId]);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const s = await organizerApi.createStaff(eventId, { ...form, duty: form.duty || null });
      setStaff((list) => [...list, s]);
      setForm({ name: "", email: "", password: "", duty: "" });
      toast(`Gate staff account created for ${s.name}`);
      onChanged?.();
    } catch (err) { setError(err.message); }
  };
  const remove = async (s) => {
    await organizerApi.removeStaff(eventId, s.user_id);
    setStaff((list) => list.filter((x) => x.user_id !== s.user_id));
    onChanged?.();
  };

  return (
    <Card>
      <h2 className="border-b border-line px-6 py-4 font-bold">Gate staff</h2>
      <ul className="divide-y divide-line">
        {staff.map((s) => (
          <li key={s.user_id} className="flex items-center justify-between gap-3 px-6 py-3 text-sm">
            <span><span className="font-medium">{s.name}</span> <span className="text-muted">· {s.email}{s.duty ? ` · ${s.duty}` : ""}</span></span>
            <Button size="xs" variant="ghost" onClick={() => remove(s)}>Remove</Button>
          </li>
        ))}
        {staff.length === 0 && <li className="px-6 py-3 text-sm text-muted">No gate staff yet.</li>}
      </ul>
      {!locked && <form onSubmit={submit} className="grid gap-3 border-t border-line p-6 sm:grid-cols-2">
        <input className={inputCls} placeholder="Name" required value={form.name} onChange={set("name")} />
        <input className={inputCls} placeholder="Email" type="email" required value={form.email} onChange={set("email")} />
        <input className={inputCls} placeholder="Temporary password" type="password" minLength={8} required value={form.password} onChange={set("password")} />
        <input className={inputCls} placeholder="Duty (e.g. Main gate)" value={form.duty} onChange={set("duty")} />
        <div className="sm:col-span-2"><ErrorBox>{error}</ErrorBox></div>
        <Button type="submit" variant="secondary" size="sm" className="self-start">Create staff account</Button>
      </form>}
    </Card>
  );
}

// Feature 4 "event notices": posted to everyone attending this (published) event.
function Announcements({ event }) {
  const toast = useToast();
  const [items, setItems] = useState([]);
  const [form, setForm] = useState({ title: "", body: "" });
  const [error, setError] = useState("");
  useEffect(() => { organizerApi.announcements(event.id).then(setItems).catch(() => {}); }, [event.id]);
  const open = event.status === "published" && new Date(event.ends_at) > new Date();

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const a = await organizerApi.announce(event.id, form);
      setItems((list) => [a, ...list]);
      setForm({ title: "", body: "" });
      toast(`Announcement sent to ${event.attendee_count} registered attendee${event.attendee_count === 1 ? "" : "s"}`);
    } catch (err) { setError(err.message); }
  };
  const remove = async (a) => {
    try {
      await organizerApi.deleteAnnouncement(event.id, a.id);
      setItems((list) => list.filter((x) => x.id !== a.id));
    } catch (err) { toast(err.message, "error"); }
  };

  return (
    <Card>
      <h2 className="border-b border-line px-6 py-4 font-bold">Announcements</h2>
      <ul className="divide-y divide-line">
        {items.map((a) => (
          <li key={a.id} className="flex items-start justify-between gap-3 px-6 py-3 text-sm">
            <span><span className="font-medium">{a.title}</span><span className="block text-muted">{a.body}</span>
              <span className="text-xs text-muted">{new Date(a.created_at).toLocaleString()}</span></span>
            <Button size="xs" variant="ghost" onClick={() => remove(a)}>Delete</Button>
          </li>
        ))}
        {items.length === 0 && <li className="px-6 py-3 text-sm text-muted">No announcements yet.</li>}
      </ul>
      {open ? (
        <form onSubmit={submit} className="flex flex-col gap-3 border-t border-line p-6">
          <input className={inputCls} placeholder="Title (e.g. Doors open at 9:30)" required minLength={3} maxLength={150}
            value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          <textarea className={inputCls} rows={3} placeholder="Message to attendees" required minLength={3} maxLength={2000}
            value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} />
          <ErrorBox>{error}</ErrorBox>
          <Button type="submit" variant="secondary" size="sm" className="self-start">Send announcement</Button>
        </form>
      ) : (
        <p className="border-t border-line px-6 py-3 text-xs text-muted">
          Announcements can be sent once the event is published, until it ends.
        </p>
      )}
    </Card>
  );
}

// ---------- page ----------
export default function OrganizerEventDetail() {
  const { eventId } = useParams();
  const toast = useToast();
  const [event, setEvent] = useState(null);
  const [rooms, setRooms] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [error, setError] = useState("");
  const [editor, setEditor] = useState(null);     // null | { session?: card }
  const [editingEvent, setEditingEvent] = useState(false);
  const [cancelling, setCancelling] = useState(null);

  const load = useCallback(() => Promise.all([
    organizerApi.event(eventId), organizerApi.rooms(eventId), organizerApi.sessions(eventId),
  ]).then(([e, r, s]) => { setEvent(e); setRooms(r); setSessions(s); }).catch((e) => setError(e.message)), [eventId]);

  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                    // real time: fresh seats, counts and states every minute

  const run = (fn, msg) => async () => {
    try { await fn(); toast(msg); load(); } catch (e) { toast(e.message, "error"); }
  };

  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!event) return <Spinner />;
  const published = event.status === "published";
  const removed = event.status === "removed" || event.status === "cancelled";   // locked by an administrator

  return (
    <div className="flex flex-col gap-7">
      <Link to="/organizer" className="text-sm font-semibold text-brand">← My Events</Link>
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center gap-3">
            <h1 className="text-[30px] font-bold leading-[38px] text-ink">{event.title}</h1>
            <StatusPill status={event.status} />
          </div>
          <p className="text-[15px] text-muted">
            {fmtDate(event.starts_at, event.timezone)} – {fmtDate(event.ends_at, event.timezone)} ({event.timezone})
            {event.venue ? ` · ${event.venue.name}` : ""}
          </p>
          {event.description && <p className="max-w-3xl text-sm text-muted">{event.description}</p>}
        </div>
        {!removed && (
          <div className="flex gap-3">
            <Button variant="secondary" onClick={() => setEditingEvent(true)}>Edit event</Button>
            {published && (
              <Button variant="secondary" onClick={run(() => organizerApi.unpublish(event.id), "Event unpublished - hidden from attendees")}>
                Unpublish
              </Button>
            )}
            {event.status === "pending_review" && <Button disabled>Awaiting admin approval</Button>}
            {(event.status === "draft" || event.status === "rejected") && (
              <Button disabled={!event.readiness.ready} title={event.readiness.missing.join("; ")}
                onClick={run(() => organizerApi.submit(event.id), "Sent to the administrators for approval")}>
                {event.status === "rejected" ? "Resubmit for approval" : "Submit for approval"}
              </Button>
            )}
          </div>
        )}
      </div>
      {event.status === "pending_review" && (
        <div className="rounded-xl border border-warning/20 bg-warning-soft px-5 py-4 text-sm text-ink">
          <b className="text-warning">Waiting for administrator approval.</b> Attendees cannot see this event yet. You can keep
          adding rooms and sessions meanwhile - you will get a notification when it is approved or rejected.
        </div>
      )}
      {(event.status === "draft" || event.status === "rejected") && (
        <SubmitChecklist event={event} onSubmit={run(() => organizerApi.submit(event.id), "Sent to the administrators for approval")} />
      )}
      {event.status === "rejected" && (
        <ErrorBox>Rejected by an administrator: {event.moderation_note || "no reason given"}. Fix the issue, then resubmit for approval.</ErrorBox>
      )}
      {event.status === "removed" && event.moderation_note && <ErrorBox>Removed by an administrator: {event.moderation_note}</ErrorBox>}
      {event.status === "cancelled" && (
        <ErrorBox>Cancelled by an administrator{event.moderation_note ? `: ${event.moderation_note}` : ""}. This event can no longer be changed.</ErrorBox>
      )}

      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <Card>
          <div className="flex items-center justify-between border-b border-line px-6 py-4">
            <h2 className="font-bold">Sessions ({sessions.length})</h2>
            {!removed && <Button size="sm" onClick={() => setEditor({})}>+ Add session</Button>}
          </div>
          <ul className="divide-y divide-line">
            {sessions.map((s) => (
              <li key={s.session_id} className="flex flex-col justify-between gap-2 px-6 py-3 sm:flex-row sm:flex-wrap sm:items-center">
                <div className="flex min-w-0 flex-col gap-0.5">
                  <span className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                    {s.title}
                    {s.is_featured && <Pill>Featured</Pill>}
                    {s.status !== "scheduled" && <Pill tone={s.status === "cancelled" ? "danger" : "warning"}>{s.status}</Pill>}
                  </span>
                  <span className="text-xs text-muted">
                    {s.type} · {s.date_label} ({s.time_label})
                    {" · "}{s.room || "No room"} · {s.registered}/{s.capacity} registered
                  </span>
                  <span className="text-xs text-muted">
                    {s.speakers.length ? `Speaker: ${s.speakers.join(", ")}` : "No speaker set"}
                    {s.tags.length ? ` · Tags: ${s.tags.join(", ")}` : " · No interest tags (won't be recommended)"}
                  </span>
                </div>
                {!removed && (
                  <div className="flex shrink-0 gap-2">
                    {s.status === "cancelled" ? (
                      <Button size="xs" variant="secondary"
                        onClick={run(() => organizerApi.reinstateSession(s.session_id), "Session reinstated - attendees were notified")}>
                        Reinstate
                      </Button>
                    ) : (
                      <>
                        <Button size="xs" variant="secondary" onClick={() => setEditor({ session: s })}>Edit</Button>
                        <Button size="xs" variant="danger" onClick={() => setCancelling(s.session_id)}>Cancel</Button>
                      </>
                    )}
                  </div>
                )}
                {cancelling === s.session_id && (
                  <div className="flex w-full flex-col gap-2 rounded-[10px] border border-danger/30 bg-danger-soft p-3 sm:basis-full">
                    <p className="text-[13px] font-semibold text-ink">
                      Cancel “{s.title}”? {s.registered > 0
                        ? `${s.registered} registered attendee${s.registered === 1 ? "" : "s"} will be notified and it leaves their timetables.`
                        : "Nobody has registered yet."} You can reinstate it later.
                    </p>
                    <div className="flex gap-2">
                      <Button size="xs" variant="danger"
                        onClick={async () => { setCancelling(null); await run(() => organizerApi.cancelSession(s.session_id), "Session cancelled - attendees were notified")(); }}>
                        Yes, cancel session
                      </Button>
                      <Button size="xs" variant="ghost" onClick={() => setCancelling(null)}>Keep it</Button>
                    </div>
                  </div>
                )}
              </li>
            ))}
            {sessions.length === 0 && (
              <li className="px-6 py-8 text-center text-sm text-muted">
                No sessions yet. Click <b>+ Add session</b> to set the title, date & time, room, speakers and interest tags.
              </li>
            )}
          </ul>
        </Card>
        <div className="flex flex-col gap-6">
          <Rooms eventId={event.id} rooms={rooms} locked={removed} onAdded={() => load()} />
          <Staff eventId={event.id} locked={removed} onChanged={() => load()} />
          <Announcements event={event} />
        </div>
      </div>
      <AvailabilityPanel event={event} refreshKey={sessions.length + rooms.length + sessions.map((x) => x.starts_at).join()} />

      {editor && (
        <SessionEditor event={event} rooms={rooms} session={editor.session} onClose={() => setEditor(null)}
          onSaved={(_, edited) => { setEditor(null); toast(edited ? "Session updated" : "Session added"); load(); }} />
      )}
      {editingEvent && (
        <EventEditor event={event} onClose={() => setEditingEvent(false)}
          onSaved={() => { setEditingEvent(false); toast("Event updated"); load(); }} />
      )}
    </div>
  );
}
