// Feature 4 - Dynamic Event Experience Personalization: the attendee's home.
// The backend decides WHICH sections appear and in WHAT ORDER (relevance, urgency and
// attendee state); this page only renders them in the order received and explains why.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { authApi, dashboardApi, notificationsApi } from "../../api/endpoints.js";
import { useAuth } from "../../auth/AuthContext.jsx";
import EventCard from "../../components/EventCard.jsx";
import SessionDetailsModal from "../../components/feature1/SessionDetailsModal.jsx";
import { Icon, icons } from "../../components/icons.jsx";
import { Button, Card, CloseButton, ErrorBox, Modal, Pill, Spinner, useToast } from "../../components/ui.jsx";
import { useLiveRefresh, useNow } from "../../hooks/useLive.js";
import useSessionActions from "../../hooks/useSessionActions.js";
import { untilText } from "../../utils/time.js";

const SEVERITY_TONE = { high: "danger", medium: "warning", low: "brand" };

function ago(iso, now = Date.now()) {
  const s = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

function Section({ c, children, right }) {
  const [why, setWhy] = useState(false);
  return (
    <Card className="flex flex-col gap-4 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-bold text-ink">{c.title}</h2>
          <p className="text-[13px] text-muted">{c.reasons.join(" · ")}</p>
        </div>
        <div className="flex items-center gap-2">
          {right}
          <button type="button" onClick={() => setWhy(!why)} className="text-xs font-semibold text-brand">
            {why ? "Hide" : "Why here?"}
          </button>
        </div>
      </div>
      {why && (
        <p className="rounded-[10px] bg-canvas px-3 py-2 text-xs text-muted">
          Priority {c.priority} = 50% urgency ({Math.round(c.factors.urgency * 100)}%) + 35% relevance
          ({Math.round(c.factors.relevance * 100)}%) + 15% your situation ({Math.round(c.factors.state * 100)}%).
          Sections are ordered by priority.
        </p>
      )}
      {children}
    </Card>
  );
}

function SessionRow({ s, now, reminders }) {
  // Countdown recomputed from the session's real start time on every tick, not frozen text.
  const start = new Date(s.starts_at).getTime(), end = new Date(s.ends_at).getTime();
  const live = start <= now && now < end;
  const minutes = (start - now) / 60000;
  const reminder = reminders && !live && minutes > 0 && minutes <= 24 * 60;
  if (end <= now) return null;                         // finished since the last refresh
  return (
    <div className="flex flex-col gap-1 rounded-[10px] border border-line px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 flex-col gap-0.5">
        <p className="text-xs font-semibold text-brand">{s.event_title}</p>
        <p className="font-semibold text-ink">{s.title}</p>
        <p className="flex flex-wrap items-center gap-x-3 text-[13px] text-muted">
          <span className="flex items-center gap-1"><Icon src={icons.clock} size={13} />{s.date_label} · {s.time_label}</span>
          {s.room && <span className="flex items-center gap-1"><Icon src={icons.pin} size={13} />{s.room}</span>}
        </p>
        {s.clashes_with?.length > 0 && (
          <p className="text-[12px] font-medium text-danger">Same time as “{s.clashes_with[0].title}”</p>
        )}
      </div>
      <div className="flex shrink-0 flex-col items-start gap-1 sm:items-end">
        {live ? <Pill tone="success">Happening now</Pill> : <Pill>Starts {untilText(minutes)}</Pill>}
        {reminder && <span className="text-xs font-medium text-warning">Reminder: starts {untilText(minutes)}{s.room ? ` in ${s.room}` : ""}</span>}
      </div>
    </div>
  );
}

function Preferences({ attendeeId, onClose, onSaved }) {
  const toast = useToast();
  const [data, setData] = useState(null);
  useEffect(() => { dashboardApi.preferences(attendeeId).then(setData).catch((e) => toast(e.message, "error")); },
    [attendeeId, toast]);
  const toggle = async (key) => {
    const value = !data.preferences[key];
    // Flip at once (the click must visibly work), then confirm with the server; undo on failure.
    setData((d) => ({ ...d, preferences: { ...d.preferences, [key]: value } }));
    try {
      const next = await dashboardApi.savePreferences(attendeeId, { [key]: value });
      setData(next);
      onSaved();
    } catch (e) {
      setData((d) => ({ ...d, preferences: { ...d.preferences, [key]: !value } }));
      toast(`Could not save: ${e.message}`, "error");
    }
  };
  return (
    <Modal onClose={onClose} width="max-w-[520px]">
      <div className="flex items-center justify-between border-b border-line px-6 py-4">
        <h2 className="font-bold">Notification preferences</h2>
        <CloseButton onClick={onClose} />
      </div>
      {!data ? <Spinner /> : (
        <div className="flex flex-col gap-3 px-6 py-5">
          {data.options.map((o) => (
            <label key={o.key} className="flex cursor-pointer items-start gap-3 text-sm">
              <input type="checkbox" className="mt-0.5" checked={data.preferences[o.key]} onChange={() => toggle(o.key)} />
              <span>{o.label}</span>
            </label>
          ))}
          <p className="mt-2 rounded-[10px] bg-canvas px-3 py-2 text-xs text-muted">
            Always on: {data.always_on}. Missing these could send you to the wrong room.
          </p>
        </div>
      )}
    </Modal>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const toast = useToast();
  const actions = useSessionActions(user.id);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [details, setDetails] = useState(null);
  const [prefsOpen, setPrefsOpen] = useState(false);

  const load = useCallback(() => dashboardApi.get(user.id).then(setData).catch((e) => setError(e.message)), [user.id]);
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                                 // re-rank with fresh data every minute / on return
  const now = useNow();                                 // countdowns tick every 30 s in between

  // Any action changes the attendee's state, so the dashboard is recomputed and re-ordered.
  const after = (fn) => async (s) => { await fn(s); load(); };
  const register = after(actions.register);
  const schedule = after(actions.schedule);
  const unregister = after(actions.unregister);

  const dismiss = async (n) => {
    try { await notificationsApi.read(n.notification_id); load(); } catch (e) { toast(e.message, "error"); }
  };
  const sendVerification = async () => {
    try {
      const r = await authApi.requestVerification();
      toast(r.dev_verification_url ? "Verification link created - check the server log / email" : r.message);
    } catch (e) { toast(e.message, "error"); }
  };

  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Spinner />;

  const card = (s, extra = {}) => (
    <EventCard key={s.session_id} session={actions.withLive(s)} registered={actions.registered.has(s.session_id)}
      onRegister={() => register(s)} onOpen={() => setDetails(s)} {...extra} />
  );

  const render = (c) => {
    switch (c.key) {
      case "up_next":
        return (
          <Section key={c.key} c={c} right={<Link to="/schedule" className="text-xs font-semibold text-brand">My Schedule →</Link>}>
            <div className="flex flex-col gap-2">{c.items.map((s) => <SessionRow key={s.session_id} s={s} now={now} reminders={data.preferences.reminders} />)}</div>
            {c.total > c.items.length && <p className="text-xs text-muted">+ {c.total - c.items.length} more in My Schedule</p>}
          </Section>
        );
      case "action_needed":
        return (
          <Section key={c.key} c={c}>
            <ul className="flex flex-col gap-2">
              {c.items.map((a, i) => (
                <li key={i} className="flex items-start justify-between gap-3 rounded-[10px] border border-line px-4 py-3">
                  <span className="flex items-start gap-2 text-sm text-ink">
                    <Pill tone={SEVERITY_TONE[a.severity]}>{a.severity}</Pill>{a.text}
                  </span>
                  <Link to={a.link} className="shrink-0 text-xs font-semibold text-brand">Fix →</Link>
                </li>
              ))}
            </ul>
          </Section>
        );
      case "notices":
        return (
          <Section key={c.key} c={c}>
            <ul className="flex flex-col gap-2">
              {c.items.map((n, i) => (
                <li key={i} className="flex items-start justify-between gap-3 rounded-[10px] border border-line px-4 py-3">
                  <div className="flex flex-col gap-0.5">
                    <p className="text-xs font-semibold text-brand">
                      {n.kind === "announcement" ? `Announcement · ${n.event_title}` : "Change to your plans"} · {ago(n.created_at, now)}
                    </p>
                    <p className="font-semibold text-ink">{n.title}</p>
                    {n.body && <p className="text-[13px] text-muted">{n.body}</p>}
                  </div>
                  {n.notification_id && <Button size="xs" variant="ghost" onClick={() => dismiss(n)}>Dismiss</Button>}
                </li>
              ))}
            </ul>
          </Section>
        );
      case "my_events":
        return (
          <Section key={c.key} c={c}>
            <div className="grid gap-3 md:grid-cols-2">
              {c.items.map((e) => (
                <Link key={e.event_id} to={`/events/${e.event_id}`} className="flex flex-col gap-1 rounded-[10px] border border-line px-4 py-3 hover:border-brand/50">
                  <p className="text-xs font-semibold text-brand">{e.organizer}</p>
                  <p className="font-semibold text-ink">{e.title}</p>
                  <p className="text-[13px] text-muted">{e.date_label}{e.venue ? ` · ${e.venue}` : ""}</p>
                  <p className="text-[13px] text-muted">
                    {new Date(e.starts_at).getTime() <= now ? "Running now" : `Starts ${untilText((new Date(e.starts_at).getTime() - now) / 60000)}`}
                    {" · "}{e.your_sessions} of your session{e.your_sessions === 1 ? "" : "s"}
                  </p>
                  {e.ticket && <p className="text-[13px] font-medium text-ink">Ticket: {e.ticket.status}{e.ticket.checked_in ? " · checked in" : ""}</p>}
                  {e.entry_window && (
                    <p className="text-[13px] font-medium text-ink">
                      Entry window: {new Date(e.entry_window.starts_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                      –{new Date(e.entry_window.ends_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    </p>
                  )}
                </Link>
              ))}
            </div>
          </Section>
        );
      case "recommended":
        return (
          <Section key={c.key} c={c} right={<Link to="/discover" className="text-xs font-semibold text-brand">All recommendations →</Link>}>
            <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-4">
              {c.items.map((s) => card(s, {
                badge: `${s.match_score}% match`,
                highlight: s.related_to?.length ? `Related to “${s.related_to[0].title}” you registered for` : s.why,
              }))}
            </div>
          </Section>
        );
      case "popular":
        return (
          <Section key={c.key} c={c}>
            <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
              {c.popular.map((s) => card(s, { badge: s.badge, highlight: s.highlight, highlightTone: "popular" }))}
              {c.featured.filter((f) => !c.popular.some((p) => p.session_id === f.session_id))
                .map((s) => card(s, { badge: "Featured", highlight: s.highlight, highlightTone: "popular" }))}
            </div>
          </Section>
        );
      case "networking":
        return (
          <Section key={c.key} c={c} right={<Link to="/networking" className="text-xs font-semibold text-brand">Networking →</Link>}>
            {!c.opted_in ? (
              <Link to="/networking" className="self-start"><Button>Turn on networking</Button></Link>
            ) : (
              <div className="grid gap-3 md:grid-cols-3">
                {c.items.map((m) => (
                  <Link key={m.user_id} to="/networking" className="flex flex-col gap-1 rounded-[10px] border border-line px-4 py-3 hover:border-brand/50">
                    <div className="flex items-center justify-between gap-2">
                      <p className="font-semibold text-ink">{m.name}</p><Pill>{m.match_score}%</Pill>
                    </div>
                    {m.headline && <p className="text-[13px] text-muted">{m.headline}</p>}
                    {m.shared_interests.length > 0 && <p className="text-xs text-muted">Shared: {m.shared_interests.join(", ")}</p>}
                  </Link>
                ))}
                {c.pending_incoming > 0 && c.items.length === 0 && (
                  <p className="text-sm text-muted">Open Networking to answer your requests.</p>
                )}
              </div>
            )}
          </Section>
        );
      case "get_started":
        return (
          <Section key={c.key} c={c}>
            <ul className="flex flex-col gap-2">
              {c.steps.map((s) => (
                <li key={s.key} className="flex items-center justify-between gap-3 text-sm">
                  <span className={s.done ? "text-muted line-through" : "text-ink"}>{s.done ? "✓ " : "○ "}{s.label}</span>
                  {!s.done && (s.action === "request_verification"
                    ? <Button size="xs" variant="secondary" onClick={sendVerification}>Send link</Button>
                    : <Link to={s.link} className="text-xs font-semibold text-brand">Go →</Link>)}
                </li>
              ))}
            </ul>
          </Section>
        );
      default:
        return null;
    }
  };

  const s = data.summary;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-end">
        <div className="flex flex-col gap-1.5">
          <h1 className="text-[30px] font-bold leading-[38px] text-ink">Hi, {user.name.split(" ")[0]}</h1>
          <p className="text-[15px] text-muted">{data.headline}</p>
        </div>
        <Button variant="secondary" icon={icons.bell} onClick={() => setPrefsOpen(true)}>Notification preferences</Button>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {[["Upcoming sessions", s.upcoming_sessions], ["Events", s.events], ["Saved sessions", s.saved_sessions],
          ["Connections", s.connections], ["Unread notifications", s.unread_notifications]].map(([label, value]) => (
          <div key={label} className="rounded-[10px] border border-line bg-white px-4 py-3">
            <p className="text-xs text-muted">{label}</p>
            <p className="text-2xl font-bold text-ink">{value}</p>
          </div>
        ))}
      </div>

      {data.components.length === 0 ? (
        <Card className="p-10 text-center text-sm text-muted">No events are open yet. Check back soon.</Card>
      ) : data.components.map(render)}

      {details && (
        <SessionDetailsModal attendeeId={user.id} session={actions.withLive(details)}
          registered={actions.registered.has(details.session_id)} scheduled={actions.scheduled.has(details.session_id)}
          onRegister={() => register(details)} onUnregister={() => unregister(details)}
          onSchedule={() => schedule(details)} onClose={() => setDetails(null)} />
      )}
      {prefsOpen && <Preferences attendeeId={user.id} onClose={() => setPrefsOpen(false)} onSaved={load} />}
    </div>
  );
}
