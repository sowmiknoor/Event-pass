// Common workflow 2 - administrator responsibilities.
import { Fragment, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { adminApi, organizerApi } from "../../api/endpoints.js";
import { Button, Card, ErrorBox, Pill, Spinner, inputCls, useToast } from "../../components/ui.jsx";
import { StatusPill, fmtDate } from "../organizer/OrganizerEvents.jsx";
import { useLiveRefresh } from "../../hooks/useLive.js";

const ROLES = ["attendee", "organizer", "gate_staff", "admin"];
const TABS = [["approvals", "Event approvals"], ["organizers", "Organizer applications"], ["users", "Users"],
  ["permissions", "Permissions"], ["events", "All events"], ["sessions", "All sessions"], ["audit", "Audit log"]];

function useLoad(fn, deps) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => fn().then(setData).catch((e) => setError(e.message)), deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                    // live counts for the administrator
  return { data, error, load };
}

/** Inline confirmation with a note box. Replaces window.prompt(), which embedded
 *  browsers (e.g. the VS Code browser) block silently. */
function ConfirmPanel({ title, confirmLabel, danger, noteLabel, noteRequired, onConfirm, onCancel }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try { await onConfirm(note.trim() || null); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit}
      className={`flex flex-col gap-3 rounded-[10px] border p-4 ${danger ? "border-danger/30 bg-danger-soft" : "border-brand-tint bg-brand-soft"}`}>
      <p className="text-sm font-semibold text-ink">{title}</p>
      <textarea className={inputCls} rows={2} autoFocus value={note} onChange={(e) => setNote(e.target.value)}
        placeholder={noteLabel} required={noteRequired} minLength={noteRequired ? 3 : undefined} />
      <div className="flex gap-2">
        <Button type="submit" size="sm" variant={danger ? "danger" : "primary"} disabled={busy}>
          {busy ? "Saving…" : confirmLabel}
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

function Organizers() {
  const toast = useToast();
  const [status, setStatus] = useState("pending");
  const { data, error, load } = useLoad(() => adminApi.organizers(status || undefined), [status]);
  const [pending, setPending] = useState(null); // { id, action: "approve" | "reject" }
  const review = async (o, action, note) => {
    try {
      await (action === "approve" ? adminApi.approve : adminApi.reject)(o.user_id, note);
      toast(`${o.organization_name} ${action === "approve" ? "approved" : "rejected"}`);
      setPending(null);
      load();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  return (
    <Card>
      <div className="flex items-center justify-between border-b border-line px-6 py-4">
        <h2 className="font-bold">Organizer applications</h2>
        <select className={`${inputCls} !w-40`} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="pending">Pending</option><option value="approved">Approved</option>
          <option value="rejected">Rejected</option><option value="">All</option>
        </select>
      </div>
      <ErrorBox>{error}</ErrorBox>
      {!data ? <Spinner /> : data.length === 0 ? <p className="p-6 text-sm text-muted">No applications.</p> : (
        <ul className="divide-y divide-line">
          {data.map((o) => (
            <li key={o.user_id} className="flex flex-col gap-3 px-6 py-4">
             <div className="flex flex-col justify-between gap-3 lg:flex-row lg:items-center">
              <div className="flex flex-col gap-1 text-sm">
                <span className="flex items-center gap-2 font-semibold">{o.organization_name}<Pill tone={o.status === "approved" ? "success" : o.status === "rejected" ? "danger" : "warning"}>{o.status}</Pill></span>
                <span className="text-muted">{o.name} · {o.email} · {o.contact_phone || o.phone || "no phone"}{o.website ? ` · ${o.website}` : ""}</span>
                {o.description && <span className="text-muted">{o.description}</span>}
                {o.review_note && <span className="text-xs text-muted">Note: {o.review_note}</span>}
              </div>
              <div className="flex gap-2">
                {o.status !== "approved" && (
                  <Button size="sm" onClick={() => setPending({ id: o.user_id, action: "approve" })}>Approve</Button>
                )}
                {o.status !== "rejected" && (
                  <Button size="sm" variant="danger" onClick={() => setPending({ id: o.user_id, action: "reject" })}>Reject</Button>
                )}
              </div>
             </div>
              {pending?.id === o.user_id && (
                <ConfirmPanel
                  title={pending.action === "approve"
                    ? `Approve ${o.organization_name}? They will be able to create and publish events.`
                    : `Reject ${o.organization_name}? They will not be able to create events.`}
                  confirmLabel={pending.action === "approve" ? "Confirm approval" : "Confirm rejection"}
                  danger={pending.action === "reject"}
                  noteLabel={pending.action === "approve" ? "Note (optional)" : "Reason (optional, saved in the audit log)"}
                  onConfirm={(note) => review(o, pending.action, note)}
                  onCancel={() => setPending(null)} />
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Users() {
  const toast = useToast();
  const [role, setRole] = useState("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const PAGE_SIZE = 50;
  const { data, error, load } = useLoad(() => adminApi.users({ role, q: search, limit: PAGE_SIZE, offset: page * PAGE_SIZE }),
    [role, search, page]);
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const [roleChange, setRoleChange] = useState(null);   // { user, role }
  const update = async (u, body, msg) => {
    try { await adminApi.updateUser(u.id, body); toast(msg); setRoleChange(null); load(); }
    catch (e) { toast(e.message, "error"); }
  };
  return (
    <Card>
      <form className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4" onSubmit={(e) => { e.preventDefault(); setPage(0); setSearch(q); }}>
        <h2 className="mr-auto font-bold">Users {data && <span className="font-normal text-muted">({data.total})</span>}</h2>
        <input className={`${inputCls} !w-56`} placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className={`${inputCls} !w-40`} value={role} onChange={(e) => { setPage(0); setRole(e.target.value); }}>
          <option value="">All roles</option>{ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
      </form>
      <ErrorBox>{error}</ErrorBox>
      {!data ? <Spinner /> : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-muted"><tr>{["Name", "Email", "Phone", "Role", "Registrations", "Status", ""].map((h) => <th key={h} className="px-6 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-line">
              {data.users.map((u) => (
                <Fragment key={u.id}>
                <tr>
                  <td className="px-6 py-2.5 font-medium">
                    {u.name}
                    {u.organization && <span className="block text-xs font-normal text-muted">{u.organization}</span>}
                  </td>
                  <td className="px-6 py-2.5 text-muted">{u.email}</td>
                  <td className="whitespace-nowrap px-6 py-2.5 text-muted">{u.phone || "—"}</td>
                  <td className="px-6 py-2.5">
                    <select className="rounded-md border border-line bg-white px-2 py-1 text-xs"
                      value={roleChange?.user.id === u.id ? roleChange.role : u.role}
                      onChange={(e) => setRoleChange(e.target.value === u.role ? null : { user: u, role: e.target.value })}>
                      {ROLES.map((r) => <option key={r}>{r}</option>)}
                    </select>
                  </td>
                  <td className="whitespace-nowrap px-6 py-2.5 text-muted">
                    {u.role === "attendee" ? `${u.registrations} in ${u.events_registered} event${u.events_registered === 1 ? "" : "s"}` : "—"}
                  </td>
                  <td className="px-6 py-2.5"><Pill tone={u.is_active ? "success" : "danger"}>{u.is_active ? "active" : "disabled"}</Pill></td>
                  <td className="px-6 py-2.5 text-right">
                    <Button size="xs" variant={u.is_active ? "danger" : "secondary"}
                      onClick={() => update(u, { is_active: !u.is_active }, u.is_active ? `${u.name} disabled` : `${u.name} re-activated`)}>
                      {u.is_active ? "Disable" : "Enable"}
                    </Button>
                  </td>
                </tr>
                {roleChange?.user.id === u.id && (
                  <tr>
                    <td colSpan={7} className="bg-brand-soft px-6 py-3">
                      <div className="flex flex-wrap items-center gap-3 text-sm">
                        <span>Change <b>{u.name}</b> from <b>{u.role}</b> to <b>{roleChange.role}</b>? Their access changes immediately
                          {roleChange.role === "organizer" ? " (as a pending organizer)" : ""}.</span>
                        <Button size="xs" onClick={() => update(u, { role: roleChange.role }, `${u.name} is now ${roleChange.role}`)}>
                          Confirm
                        </Button>
                        <Button size="xs" variant="ghost" onClick={() => setRoleChange(null)}>Cancel</Button>
                      </div>
                    </td>
                  </tr>
                )}
                </Fragment>
              ))}
            </tbody>
          </table>
          {pages > 1 && (
            <div className="flex items-center justify-end gap-3 border-t border-line px-6 py-3 text-sm text-muted">
              <span>Page {page + 1} of {pages} · showing {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, data.total)} of {data.total}</span>
              <Button size="xs" variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
              <Button size="xs" variant="secondary" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function Permissions() {
  const toast = useToast();
  const { data, error, load } = useLoad(() => adminApi.permissions(), []);
  const [draft, setDraft] = useState(null);
  useEffect(() => { if (data) setDraft(Object.fromEntries(Object.entries(data.roles).map(([r, p]) => [r, new Set(p)]))); }, [data]);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data || !draft) return <Spinner />;

  const toggle = (role, key) => setDraft((d) => {
    const next = new Set(d[role]); next.has(key) ? next.delete(key) : next.add(key); return { ...d, [role]: next };
  });
  const save = async (role) => {
    try { await adminApi.setPermissions(role, [...draft[role]]); toast(`Permissions saved for ${role}`); load(); }
    catch (e) { toast(e.message, "error"); }
  };
  const roles = Object.keys(data.roles);
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-line text-xs text-muted">
          <tr><th className="px-6 py-3 font-medium">Permission</th>{roles.map((r) => <th key={r} className="px-4 py-3 text-center font-medium">{r}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-line">
          {data.catalog.map((p) => (
            <tr key={p.key}>
              <td className="px-6 py-2.5"><span className="font-mono text-xs text-ink">{p.key}</span><br /><span className="text-xs text-muted">{p.description}</span></td>
              {roles.map((r) => (
                <td key={r} className="px-4 py-2.5 text-center">
                  <input type="checkbox" checked={draft[r].has(p.key)} disabled={!data.editable_roles.includes(r)} onChange={() => toggle(r, p.key)} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        <tfoot className="border-t border-line">
          <tr><td className="px-6 py-3 text-xs text-muted">Administrators always hold every permission.</td>
            {roles.map((r) => <td key={r} className="px-4 py-3 text-center">{data.editable_roles.includes(r) && <Button size="xs" onClick={() => save(r)}>Save</Button>}</td>)}
          </tr>
        </tfoot>
      </table>
    </Card>
  );
}

const PHASES = [["", "All"], ["running", "Running now"], ["upcoming", "Upcoming (booked)"],
  ["pending_review", "Awaiting approval"], ["rejected", "Rejected"], ["cancelled", "Cancelled"], ["past", "Past"],
  ["removed", "Removed"], ["draft", "Drafts"]];
const PHASE_PILL = { running: ["success", "running now"], upcoming: ["brand", "upcoming · approved"], past: ["neutral", "past"] };

function downloadCsv(filename, rows) {
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const blob = new Blob([rows.map((r) => r.map(esc).join(",")).join("\n")], { type: "text/csv" });
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: filename });
  a.click();
  URL.revokeObjectURL(a.href);
}

/** Everyone registered for the event, with contact details and their sessions. */
function AttendeesPanel({ event }) {
  const { data, error } = useLoad(() => adminApi.eventAttendees(event.id), [event.id]);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Spinner label="Loading attendees…" />;
  const exportCsv = () => downloadCsv(`${event.title.replace(/\W+/g, "-")}-attendees.csv`, [
    ["Name", "Email", "Phone", "Email verified", "Sessions", "First registered"],
    ...data.attendees.map((a) => [a.name, a.email, a.phone, a.email_verified ? "yes" : "no",
      a.sessions.map((x) => `${x.title} (${x.when})`).join("; "), new Date(a.first_registered).toLocaleString()]),
  ]);
  return (
    <div className="flex flex-col gap-3 rounded-[10px] border border-line bg-canvas p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-ink">
          {data.total_attendees} attendee{data.total_attendees === 1 ? "" : "s"} · {data.total_registrations} session registration{data.total_registrations === 1 ? "" : "s"}
        </p>
        {data.total_attendees > 0 && <Button size="xs" variant="secondary" onClick={exportCsv}>Download CSV</Button>}
      </div>
      {data.total_attendees === 0 ? <p className="text-sm text-muted">Nobody has registered yet.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead className="text-xs text-muted"><tr>
              {["Name", "Email", "Phone", "Verified", "Registered sessions", "First registered"].map((h) => <th key={h} className="py-1.5 pr-4 font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-line">
              {data.attendees.map((a) => (
                <tr key={a.user_id} className="align-top">
                  <td className="py-2 pr-4 font-medium text-ink">{a.name}</td>
                  <td className="py-2 pr-4"><a className="text-brand" href={`mailto:${a.email}`}>{a.email}</a></td>
                  <td className="py-2 pr-4">{a.phone || "-"}</td>
                  <td className="py-2 pr-4">{a.email_verified ? "yes" : "no"}</td>
                  <td className="py-2 pr-4">{a.sessions.map((x) => <div key={x.session_id}>{x.title} <span className="text-muted">· {x.when}{x.status === "cancelled" ? " · cancelled" : ""}</span></div>)}</td>
                  <td className="whitespace-nowrap py-2 pr-4 text-muted">{new Date(a.first_registered).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const SESSION_TONE = { scheduled: "success", moved: "warning", cancelled: "danger" };

function SessionAttendees({ session }) {
  const { data, error } = useLoad(() => adminApi.sessionAttendees(session.session_id), [session.session_id]);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Spinner label="Loading attendees…" />;
  return (
    <div className="rounded-[10px] border border-line bg-canvas p-3 text-[13px]">
      <p className="mb-2 font-semibold text-ink">{data.total} registered for “{session.title}”</p>
      {data.total === 0 ? <p className="text-muted">Nobody has registered yet.</p> : (
        <table className="w-full text-left">
          <thead className="text-xs text-muted"><tr>{["Name", "Email", "Phone", "Verified", "Registered"].map((h) => <th key={h} className="py-1 pr-4 font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-line">
            {data.attendees.map((a) => (
              <tr key={a.user_id}>
                <td className="py-1.5 pr-4 font-medium text-ink">{a.name}</td>
                <td className="py-1.5 pr-4"><a className="text-brand" href={`mailto:${a.email}`}>{a.email}</a></td>
                <td className="py-1.5 pr-4">{a.phone || "-"}</td>
                <td className="py-1.5 pr-4">{a.email_verified ? "yes" : "no"}</td>
                <td className="py-1.5 pr-4 text-muted">{new Date(a.registered_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** Every session (the cards attendees see), optionally for one event. */
function SessionsList({ eventId, compact = false, onChange }) {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [eventFilter, setEventFilter] = useState(eventId || "");
  const { data: events } = useLoad(() => (compact ? Promise.resolve([]) : adminApi.events()), [compact]);
  const { data, error, load } = useLoad(
    () => adminApi.sessions({ event_id: eventId || eventFilter || undefined, q: search || undefined }),
    [eventId, eventFilter, search]);
  const [open, setOpen] = useState(null);   // { id, panel }
  const toggle = (id, panel) => setOpen((o) => (o?.id === id && o.panel === panel ? null : { id, panel }));
  const act = async (fn, msg) => {
    try { await fn(); toast(msg); setOpen(null); load(); onChange?.(); } catch (e) { toast(e.message, "error"); }
  };

  const list = (
    <>
      <ErrorBox>{error}</ErrorBox>
      {!data ? <Spinner /> : data.length === 0 ? <p className="p-4 text-sm text-muted">No sessions.</p> : (
        <ul className="divide-y divide-line">
          {data.map((s) => {
            const panel = open?.id === s.session_id ? open.panel : null;
            return (
              <li key={s.session_id} className={`flex flex-col gap-2 ${compact ? "px-4 py-2.5" : "px-6 py-3"}`}>
                <div className="flex flex-col justify-between gap-2 lg:flex-row lg:items-center">
                  <div className="flex flex-col gap-0.5 text-sm">
                    <span className="flex flex-wrap items-center gap-2 font-semibold text-ink">
                      {s.title}
                      <Pill tone={SESSION_TONE[s.status] || "neutral"}>{s.status}</Pill>
                      {s.event_status !== "published" && <StatusPill status={s.event_status} />}
                    </span>
                    <span className="text-xs text-muted">
                      {!compact && <b className="font-semibold text-brand">{s.event_title} · </b>}
                      {s.type} · {s.date_label} ({s.time_label}) · {s.room || "no room"}
                      {s.speakers.length ? ` · ${s.speakers.join(", ")}` : ""} · {s.registered}/{s.capacity} registered
                    </span>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <Button size="xs" variant="secondary" onClick={() => toggle(s.session_id, "attendees")}>Attendees ({s.registered})</Button>
                    {s.status === "cancelled"
                      ? <Button size="xs" variant="secondary" onClick={() => act(() => organizerApi.reinstateSession(s.session_id), `“${s.title}” reinstated - attendees notified`)}>Reinstate</Button>
                      : <Button size="xs" variant="danger" onClick={() => toggle(s.session_id, "cancel")}>Cancel session</Button>}
                  </div>
                </div>
                {panel === "attendees" && <SessionAttendees session={s} />}
                {panel === "cancel" && (
                  <ConfirmPanel danger confirmLabel="Cancel session" noteLabel="Note (optional, for the audit log)"
                    title={`Cancel “${s.title}”? ${s.registered} registered attendee${s.registered === 1 ? "" : "s"} will be notified and it leaves their timetables.`}
                    onConfirm={() => act(() => organizerApi.cancelSession(s.session_id), `“${s.title}” cancelled - attendees notified`)}
                    onCancel={() => setOpen(null)} />
                )}
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
  if (compact) return <div className="rounded-[10px] border border-line bg-white">{list}</div>;
  return (
    <Card>
      <form className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4" onSubmit={(e) => { e.preventDefault(); setSearch(q); }}>
        <h2 className="mr-auto font-bold">All sessions {data && <span className="font-normal text-muted">({data.length})</span>}</h2>
        <input className={`${inputCls} !w-56`} placeholder="Search session title" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className={`${inputCls} !w-64`} value={eventFilter} onChange={(e) => setEventFilter(e.target.value)} aria-label="Event">
          <option value="">All events</option>
          {(events || []).map((e) => <option key={e.id} value={e.id}>{e.title}</option>)}
        </select>
      </form>
      {list}
    </Card>
  );
}

function SessionsTab({ onChange }) {
  return <SessionsList onChange={onChange} />;
}

function Events({ onChange }) {
  const toast = useToast();
  const [phase, setPhase] = useState("");
  const { data: all, error, load } = useLoad(() => adminApi.events(), []);
  const [open, setOpen] = useState(null);       // { id, panel: "attendees" | "cancel" | "revoke" | "remove" }
  const data = all && (phase ? all.filter((e) => e.phase === phase) : all);
  const count = (p) => (all || []).filter((e) => (p ? e.phase === p : true)).length;

  const act = async (fn, msg) => {
    try { await fn(); toast(msg); setOpen(null); load(); onChange?.(); } catch (e) { toast(e.message, "error"); }
  };
  const toggle = (id, panel) => setOpen((o) => (o?.id === id && o.panel === panel ? null : { id, panel }));

  return (
    <Card>
      <div className="flex flex-col gap-3 border-b border-line px-6 py-4">
        <h2 className="font-bold">All events</h2>
        <div className="flex flex-wrap gap-1.5">
          {PHASES.map(([key, label]) => (
            <button key={key || "all"} type="button" onClick={() => setPhase(key)}
              className={`rounded-full border px-3 py-1 text-xs font-semibold ${phase === key ? "border-brand bg-brand text-white" : "border-line bg-white text-muted hover:text-ink"}`}>
              {label} {all && <span className="opacity-70">{count(key)}</span>}
            </button>
          ))}
        </div>
      </div>
      <ErrorBox>{error}</ErrorBox>
      {!data ? <Spinner /> : data.length === 0 ? <p className="p-6 text-sm text-muted">No events in this group.</p> : (
        <ul className="divide-y divide-line">
          {data.map((ev) => {
            const [tone, label] = PHASE_PILL[ev.phase] || [];
            const panel = open?.id === ev.id ? open.panel : null;
            return (
              <li key={ev.id} className="flex flex-col gap-3 px-6 py-4">
                <div className="flex flex-col justify-between gap-3 lg:flex-row lg:items-start">
                  <div className="flex flex-col gap-0.5 text-sm">
                    <span className="flex flex-wrap items-center gap-2 font-semibold">
                      {ev.title}{label ? <Pill tone={tone}>{label}</Pill> : <StatusPill status={ev.status} />}
                    </span>
                    <span className="text-xs text-muted">
                      {fmtDate(ev.starts_at, ev.timezone)} – {fmtDate(ev.ends_at, ev.timezone)} ({ev.timezone}){ev.venue ? ` · ${ev.venue}` : ""}
                    </span>
                    <span className="text-xs text-muted">
                      by {ev.organizer.name} ({ev.organizer.email}) · {ev.session_count} sessions · {ev.attendees} attendees · {ev.registrations} registrations
                    </span>
                    {ev.moderation_note && <span className="text-xs text-danger">Reason: {ev.moderation_note}</span>}
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <Button size="xs" variant="secondary" onClick={() => toggle(ev.id, "sessions")}>
                      Sessions ({ev.session_count})
                    </Button>
                    <Button size="xs" variant="secondary" onClick={() => toggle(ev.id, "attendees")}>
                      Attendees ({ev.attendees})
                    </Button>
                    {ev.status === "published" && (
                      <Button size="xs" variant="secondary" onClick={() => toggle(ev.id, "revoke")}>Revoke approval</Button>
                    )}
                    {["published", "pending_review"].includes(ev.status) && (
                      <Button size="xs" variant="danger" onClick={() => toggle(ev.id, "cancel")}>Cancel event</Button>
                    )}
                    {ev.status === "removed"
                      ? <Button size="xs" variant="secondary" onClick={() => act(() => adminApi.restoreEvent(ev.id), "Listing restored as draft")}>Restore</Button>
                      : <Button size="xs" variant="ghost" onClick={() => toggle(ev.id, "remove")}>Remove listing</Button>}
                  </div>
                </div>
                {panel === "sessions" && <SessionsList eventId={ev.id} compact onChange={load} />}
                {panel === "attendees" && <AttendeesPanel event={ev} />}
                {panel === "cancel" && (
                  <ConfirmPanel danger title={`Cancel “${ev.title}”? It is called off for good: attendees and the organizer are notified, and it leaves everyone's timetable.`}
                    confirmLabel="Cancel event" noteLabel="Reason (required, sent to the organizer and attendees)" noteRequired
                    onConfirm={(reason) => act(() => adminApi.cancelEvent(ev.id, reason), `“${ev.title}” cancelled - organizer and attendees notified`)}
                    onCancel={() => setOpen(null)} />
                )}
                {panel === "revoke" && (
                  <ConfirmPanel danger title={`Revoke the approval of “${ev.title}”? It is hidden from attendees and sent back to the organizer to fix and resubmit.`}
                    confirmLabel="Revoke approval" noteLabel="Reason (required, sent to the organizer)" noteRequired
                    onConfirm={(reason) => act(() => adminApi.revokeEvent(ev.id, reason), `Approval of “${ev.title}” revoked - organizer notified`)}
                    onCancel={() => setOpen(null)} />
                )}
                {panel === "remove" && (
                  <ConfirmPanel danger title={`Remove “${ev.title}” from EventPass (e.g. fraudulent listing)?`}
                    confirmLabel="Remove listing" noteLabel="Reason (required, shown to the organizer)" noteRequired
                    onConfirm={(reason) => act(() => adminApi.removeEvent(ev.id, reason), "Listing removed")}
                    onCancel={() => setOpen(null)} />
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function Audit() {
  const { data, error } = useLoad(() => adminApi.auditLogs(), []);
  return (
    <Card className="overflow-x-auto">
      <ErrorBox>{error}</ErrorBox>
      {!data ? <Spinner /> : (
        <table className="w-full text-left text-sm">
          <thead className="border-b border-line text-xs text-muted"><tr>{["When", "Who", "Action", "Target", "Details"].map((h) => <th key={h} className="px-6 py-3 font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-line">
            {data.map((a) => (
              <tr key={a.id}>
                <td className="whitespace-nowrap px-6 py-2.5 text-muted">{new Date(a.at).toLocaleString()}</td>
                <td className="px-6 py-2.5">{a.actor || "system"}</td>
                <td className="px-6 py-2.5 font-mono text-xs">{a.action}</td>
                <td className="px-6 py-2.5 text-muted">{a.entity_type ? `${a.entity_type} #${a.entity_id ?? ""}` : ""}</td>
                <td className="px-6 py-2.5 font-mono text-xs text-muted">{a.details ? JSON.stringify(a.details) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

// Organizers submit every new event; an administrator approves (published, visible to
// attendees) or rejects it with a reason. The organizer is notified either way.
function EventApprovals({ onChange }) {
  const toast = useToast();
  const { data, error, load } = useLoad(() => adminApi.events("pending_review"), []);
  const [deciding, setDeciding] = useState(null);   // { id, action }
  const decide = async (ev, action, note) => {
    try {
      await (action === "approve" ? adminApi.approveEvent(ev.id, note) : adminApi.rejectEvent(ev.id, note));
      toast(action === "approve" ? `“${ev.title}” approved and published - organizer notified`
        : `“${ev.title}” rejected - organizer notified`);
      setDeciding(null);
      load();
      onChange();
    } catch (e) {
      toast(e.message, "error");
    }
  };
  return (
    <Card>
      <h2 className="border-b border-line px-6 py-4 font-bold">Events awaiting approval {data && `(${data.length})`}</h2>
      <ErrorBox>{error}</ErrorBox>
      {!data ? <Spinner /> : data.length === 0 ? (
        <p className="p-6 text-sm text-muted">No events are waiting for approval.</p>
      ) : (
        <ul className="divide-y divide-line">
          {data.map((ev) => (
            <li key={ev.id} className="flex flex-col gap-3 px-6 py-4">
              <div className="flex flex-col justify-between gap-3 lg:flex-row lg:items-start">
                <div className="flex flex-col gap-1 text-sm">
                  <span className="flex items-center gap-2 font-semibold">{ev.title}<StatusPill status={ev.status} /></span>
                  <span className="text-muted">
                    {fmtDate(ev.starts_at, ev.timezone)} – {fmtDate(ev.ends_at, ev.timezone)} ({ev.timezone})
                    {ev.venue ? ` · ${ev.venue}` : ""}{ev.category ? ` · ${ev.category}` : ""}
                  </span>
                  <span className="text-muted">Organizer: {ev.organizer.name} ({ev.organizer.email})</span>
                  {ev.description && <span className="text-ink">{ev.description}</span>}
                  <span className={ev.session_count ? "text-muted" : "text-warning"}>
                    {ev.session_count
                      ? `${ev.session_count} session${ev.session_count === 1 ? "" : "s"} planned`
                      : "No sessions added yet"}
                  </span>
                </div>
                <div className="flex shrink-0 gap-2">
                  <Button size="sm" onClick={() => setDeciding({ id: ev.id, action: "approve" })}>Approve</Button>
                  <Button size="sm" variant="danger" onClick={() => setDeciding({ id: ev.id, action: "reject" })}>Reject</Button>
                </div>
              </div>
              {deciding?.id === ev.id && (
                <ConfirmPanel
                  title={deciding.action === "approve"
                    ? `Approve “${ev.title}”? It will be published and attendees can see and register for it.`
                    : `Reject “${ev.title}”? Attendees will not see it; the organizer can fix it and resubmit.`}
                  confirmLabel={deciding.action === "approve" ? "Approve and publish" : "Reject event"}
                  danger={deciding.action === "reject"}
                  noteLabel={deciding.action === "approve" ? "Note for the organizer (optional)" : "Reason (required, sent to the organizer)"}
                  noteRequired={deciding.action === "reject"}
                  onConfirm={(note) => decide(ev, deciding.action, note)}
                  onCancel={() => setDeciding(null)} />
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function AdminConsole() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "approvals";
  const setTab = (key) => setParams({ tab: key });
  const [refreshKey, setRefreshKey] = useState(0);
  const { data: overview } = useLoad(() => adminApi.overview(), [tab, refreshKey]);
  const stats = overview && [
    ["Events awaiting approval", overview.pending_events, "approvals"],
    ["Pending organizers", overview.pending_organizers, "organizers"],
    ["Events (all)", overview.total_events, "events"],
    ["Sessions (all)", overview.total_sessions, "sessions"],
    ["Attendees", overview.users_by_role.attendee || 0, "users"],
  ];
  const View = { approvals: EventApprovals, organizers: Organizers, users: Users, permissions: Permissions,
    events: Events, sessions: SessionsTab, audit: Audit }[tab] || EventApprovals;
  return (
    <div className="flex flex-col gap-7">
      <div className="flex flex-col gap-1.5">
        <p className="text-xs font-semibold text-brand">Administrator</p>
        <h1 className="text-[30px] font-bold leading-[38px] text-ink">Admin Console</h1>
      </div>
      {stats && (
        <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
          {stats.map(([label, value, target]) => (
            <button key={label} type="button" onClick={() => setTab(target)}
              className="rounded-xl border border-line bg-white p-5 text-left hover:border-brand/40">
              <p className="text-[13px] text-muted">{label}</p><p className="text-3xl font-bold text-ink">{value}</p>
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-1 self-start rounded-xl border border-line bg-white p-1">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" onClick={() => setTab(key)}
            className={`rounded-[9px] px-3.5 py-[7px] text-[13px] font-semibold ${tab === key ? "bg-brand text-white" : "text-muted hover:text-ink"}`}>
            {label}
            {key === "approvals" && overview?.pending_events > 0 && (
              <span className={`ml-1.5 rounded-full px-1.5 text-xs ${tab === key ? "bg-white/20" : "bg-warning-soft text-warning"}`}>
                {overview.pending_events}
              </span>
            )}
          </button>
        ))}
      </div>
      <View onChange={() => setRefreshKey((k) => k + 1)} />
    </div>
  );
}
