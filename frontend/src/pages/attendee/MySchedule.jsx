// Feature 2 - Conflict-Free Smart Schedule Builder.
// Sessions come from Feature 1 ("Add to Schedule") and from registrations (locked).
// "Optimize" runs weighted interval scheduling on the backend, using each
// session's Feature 1 match score x the attendee's priority as its weight
// (Must attend is kept like a registration).
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { scheduleApi, sessionsApi } from "../../api/endpoints.js";
import { useAuth } from "../../auth/AuthContext.jsx";
import EventCard from "../../components/EventCard.jsx";
import { Icon, icons } from "../../components/icons.jsx";
import { Button, Card, ErrorBox, Pill, SectionTitle, Spinner, useToast } from "../../components/ui.jsx";
import useSessionActions from "../../hooks/useSessionActions.js";
import { useLiveRefresh } from "../../hooks/useLive.js";

const GAPS = [0, 10, 15, 30];

const timeOnly = (label) => label.split(", ").slice(1).join(", ");
// date_label comes from the backend in the event's own time zone.
const dayHeading = (dateLabel, day) => `Day ${day} · ${dateLabel}`;

function unavailableReason(item) {
  const eventLabels = { removed: "Event removed", cancelled: "Event cancelled", draft: "Event unpublished",
    rejected: "Event withdrawn", pending_review: "Event under review" };
  if (item.event_status !== "published") return eventLabels[item.event_status] || "Event unavailable";
  if (item.status === "cancelled") return "Cancelled";
  return "Already ended";
}

function Stat({ label, value, tone }) {
  return (
    <Card className="p-5">
      <p className="text-[13px] text-muted">{label}</p>
      <p className={`text-3xl font-bold ${tone === "danger" ? "text-danger" : "text-ink"}`}>{value}</p>
    </Card>
  );
}

const PRIORITIES = [["must", "Must attend"], ["high", "High (×2)"], ["normal", "Normal"], ["low", "Low (×½)"]];

function Row({ item, optimized, onRemove, onRegister, onUnregister, onPriority }) {
  const out = optimized && !item.in_timetable;
  // Before optimizing: show every overlap. After: a kept session is only "in conflict" if it
  // clashes with another kept session; a left-out one shows what in the timetable it clashes with.
  const clashes = !item.available ? [] : !optimized ? item.conflicts_with : item.clashes_with_timetable;
  const conflict = clashes.length > 0 && !out;
  return (
    <div className={`flex gap-4 ${out ? "opacity-60" : ""}`}>
      <div className="w-36 shrink-0 pt-4 text-right text-[13px] font-semibold text-ink">{timeOnly(item.time_label)}</div>
      <div className={`flex min-w-0 flex-1 flex-col gap-2 rounded-xl border bg-white p-4 ${
        conflict ? "border-danger/40" : item.in_timetable ? "border-brand/40" : "border-line"}`}>
        <div className="flex flex-wrap items-center gap-2">
          <Pill>{item.type}</Pill>
          {item.locked && <Pill tone="success">Registered</Pill>}
          {!item.available && <Pill tone="danger">{unavailableReason(item)}</Pill>}
          {item.available && !item.attendable && <Pill tone="danger">Fully booked - you can't attend</Pill>}
          {!item.locked && item.priority !== "normal" && <Pill tone={item.priority === "low" ? "neutral" : "warning"}>{item.priority_label}</Pill>}
          {item.available && item.status === "moved" && <Pill tone="warning">Rescheduled</Pill>}
          {item.available && item.in_timetable && <Pill>In timetable</Pill>}
          {item.available && out && <Pill tone="neutral">Left out</Pill>}
          <span className="ml-auto text-[13px] font-semibold text-brand">{item.preference_score}% match</span>
        </div>
        <p className="font-semibold text-ink">{item.title}</p>
        <div className="flex flex-wrap gap-x-4 text-[13px] text-muted">
          {item.room && <span className="flex items-center gap-1.5"><Icon src={icons.pin} size={14} />{item.room}</span>}
          {item.speakers.length > 0 && <span className="flex items-center gap-1.5"><Icon src={icons.mic} size={15} />{item.speakers.join(", ")}</span>}
          <span className="flex items-center gap-1.5"><Icon src={icons.users} size={14} />{item.seats_text}</span>
        </div>
        {conflict && (
          <p className="rounded-[10px] bg-danger-soft px-3 py-2 text-[13px] text-danger">
            Overlaps with {clashes.map((c) => `“${c.title}”`).join(", ")}
          </p>
        )}
        {out && clashes.length > 0 && (
          <p className="rounded-[10px] bg-chip px-3 py-2 text-[13px] text-muted">
            Clashes with {clashes.map((c) => `“${c.title}”`).join(", ")} in your timetable.
            {item.locked ? "" : " Register for it or re-optimize to swap."}
          </p>
        )}
        <div className="flex gap-2 pt-1">
          {item.locked ? (
            <Button size="xs" variant="danger" onClick={() => onUnregister(item)}>Cancel registration</Button>
          ) : (
            <>
              {item.available && item.seats_left > 0 && <Button size="xs" onClick={() => onRegister(item)}>Register</Button>}
              <Button size="xs" variant="secondary" onClick={() => onRemove(item)}>Remove</Button>
              {item.attendable && (
                <label className="ml-auto flex items-center gap-1.5 text-xs text-muted">
                  Priority
                  <select className="rounded-md border border-line bg-white px-2 py-1 text-xs text-ink" value={item.priority}
                    onChange={(e) => onPriority(item, e.target.value)}>
                    {PRIORITIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                </label>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function MySchedule() {
  const { user } = useAuth();
  const toast = useToast();
  const actions = useSessionActions(user.id);
  const [gap, setGap] = useState(0);
  const [view, setView] = useState(null);
  const [result, setResult] = useState(null);
  const [suggestions, setSuggestions] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => Promise.all([scheduleApi.view(user.id, gap), scheduleApi.suggestions(user.id, gap)])
    .then(([v, s]) => { setView(v); setSuggestions(s); })
    .catch((e) => setError(e.message)), [user.id, gap]);

  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                    // real time: fresh seats, counts and states every minute

  const act = (fn, msg) => async (item) => {
    try { await fn(item); if (msg) toast(msg); setResult(null); load(); } catch (e) { toast(e.message, "error"); }
  };
  const remove = act((i) => scheduleApi.remove(user.id, i.session_id), "Removed from your schedule");
  const unregister = act((i) => sessionsApi.unregister(i.session_id), "Registration cancelled");
  const register = act((i) => actions.register(i));
  const addSuggestion = act((i) => actions.schedule(i));
  const setPriority = async (item, priority) => {
    try {
      await scheduleApi.setPriority(user.id, item.session_id, priority);
      toast(view?.optimized ? `Priority set - timetable rebuilt` : `Priority set to ${priority}`);
      setResult(null);
      load();
    } catch (e) { toast(e.message, "error"); }
  };

  const optimize = async () => {
    setBusy(true);
    try {
      const r = await scheduleApi.optimize(user.id, gap);
      setResult(r);
      setView(r);
      setSuggestions(await scheduleApi.suggestions(user.id, gap));
      toast(`Timetable ready: ${r.summary.in_timetable} sessions, no overlaps`);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };

  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!view) return <Spinner />;

  const days = [];
  for (const item of view.items) {
    const last = days[days.length - 1];
    if (last && last.day === item.day && last.event === item.event_id) last.items.push(item);
    else days.push({ day: item.day, event: item.event_id, dateLabel: item.date_label, title: item.event_title, items: [item] });
  }
  const s = view.summary;

  return (
    <div className="flex flex-col gap-7">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div className="flex flex-col gap-1.5">
          <p className="text-xs font-semibold text-brand">Smart Schedule Builder</p>
          <h1 className="text-[30px] font-bold leading-[38px] text-ink">My Schedule</h1>
          <p className="max-w-2xl text-[15px] text-muted">
            Save sessions from Discover, then build a timetable with no overlaps that keeps your best matches.
            Sessions you registered for are always kept.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-[13px] font-medium text-ink">
            Break between sessions
            <select value={gap} onChange={(e) => { setGap(Number(e.target.value)); setResult(null); }}
              className="rounded-[10px] border border-line bg-white px-3 py-2 text-[13px]">
              {GAPS.map((g) => <option key={g} value={g}>{g ? `${g} min` : "None"}</option>)}
            </select>
          </label>
          <Button onClick={optimize} disabled={busy || view.items.length === 0} icon={icons.calendar}>
            {busy ? "Optimizing…" : view.optimized ? "Re-optimize timetable" : "Optimize timetable"}
          </Button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Saved sessions" value={s.saved} />
        <Stat label="Registered" value={s.registered} />
        {view.optimized
          ? <Stat label="Overlaps in timetable" value={s.timetable_overlaps} tone={s.timetable_overlaps ? "danger" : undefined} />
          : <Stat label="Sessions with overlaps" value={s.conflicts} tone={s.conflicts ? "danger" : undefined} />}
        <Stat label={view.optimized ? "In timetable · total match" : "Timetable"}
          value={view.optimized ? `${s.in_timetable} · ${s.timetable_score}` : "Not built yet"} />
      </div>

      {result?.warnings?.map((w) => <ErrorBox key={w}>{w}</ErrorBox>)}
      {result?.dropped?.length > 0 && (
        <Card className="p-5">
          <h2 className="font-bold text-ink">Left out of your timetable</h2>
          <ul className="mt-2 flex flex-col gap-1.5 text-sm">
            {result.dropped.map((d) => (
              <li key={d.session_id}><span className="font-semibold">{d.title}</span> <span className="text-muted">- {d.reason}</span></li>
            ))}
          </ul>
        </Card>
      )}

      {view.items.length === 0 ? (
        <Card className="flex flex-col items-center gap-2 p-12 text-center">
          <p className="font-semibold text-ink">Your schedule is empty</p>
          <p className="text-sm text-muted">Use “Add to Schedule” on Discover, or register for a session.</p>
          <Link to="/discover" className="mt-2 text-sm font-semibold text-brand">Go to Discover</Link>
        </Card>
      ) : (
        days.map((d) => (
          <section key={`${d.event}-${d.day}`} className="flex flex-col gap-3">
            <h2 className="text-lg font-bold text-ink">
              {dayHeading(d.dateLabel, d.day)} <span className="text-[13px] font-medium text-muted">· {d.title}</span>
            </h2>
            {d.items.map((item) => (
              <Row key={item.session_id} item={item} optimized={view.optimized}
                onRemove={remove} onRegister={register} onUnregister={unregister} onPriority={setPriority} />
            ))}
          </section>
        ))
      )}

      {suggestions.length > 0 && (
        <>
          <SectionTitle title="Fill your free time" icon={icons.star}
            subtitle="Recommended for your interests and free when your timetable is" />
          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
            {suggestions.map((sg) => (
              <div key={sg.session_id} className="flex flex-col gap-2">
                <EventCard session={actions.withLive(sg)} badge={`${sg.match_score}% match`} highlight={sg.why}
                  registered={actions.registered.has(sg.session_id)} onRegister={() => register(sg)} />
                <Button variant="secondary" size="sm" icon={icons.calendar} onClick={() => addSuggestion(sg)}>
                  Add to Schedule
                </Button>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
