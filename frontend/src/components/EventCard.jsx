// Figma component "event Card" (1:2). Cover shows the session type and a badge
// (match score, "#1 Popular", "Featured"); the box below explains why it is shown.
// Takes the backend `session_card` JSON, so any feature can render it.
import ScoreWorking from "./feature1/ScoreWorking.jsx";
import { Icon, icons } from "./icons.jsx";

const COVERS = ["#6366f1", "#8b5cf6", "#f97316", "#0ea5e9", "#10b981", "#14b8a6", "#64748b", "#f43f5e"];
export const coverColor = (id) => COVERS[id % COVERS.length];

const HIGHLIGHT = {
  brand: "bg-brand-soft text-brand-ink",
  popular: "bg-popular-soft text-popular-ink",
};

export function registerLabel(session) {
  return session.type === "Competition" ? "Join" : "Register";
}

export default function EventCard({ session, badge, highlight, highlightTone = "brand", registered, onRegister, onOpen, showEvent = true }) {
  const full = session.seats_left === 0;
  return (
    <article className="flex flex-col overflow-hidden rounded-[10px] border border-line bg-white">
      <button type="button" onClick={onOpen} className="flex h-32 items-start justify-between p-3.5 text-left"
        style={{ backgroundColor: coverColor(session.session_id) }} aria-label={`Details for ${session.title}`}>
        <span className="rounded-full bg-white/90 px-2.5 py-1 text-xs font-semibold text-ink">{session.type}</span>
        {badge && <span className="rounded-full bg-white px-2.5 py-1 text-xs font-bold text-brand">{badge}</span>}
      </button>

      <div className="flex flex-1 flex-col gap-3 p-[18px]">
        {showEvent && session.event_title && (
          <p className="-mb-1.5 text-xs font-semibold text-brand">Session · {session.event_title}</p>
        )}
        <button type="button" onClick={onOpen} className="text-left text-[17px] font-semibold leading-6 text-ink hover:text-brand">
          {session.title}
        </button>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted">
          <span className="flex items-center gap-1.5"><Icon src={icons.clock} size={14} />{session.time_label}</span>
          {session.room && <span className="flex items-center gap-1.5"><Icon src={icons.pin} size={14} />{session.room}</span>}
        </div>
        {highlight && (
          <p className={`rounded-[10px] px-3 py-2.5 text-[13px] leading-[18px] ${HIGHLIGHT[highlightTone]}`}>{highlight}</p>
        )}
        {session.score_explained && <ScoreWorking session={session} compact />}
        {!registered && session.clashes_with?.length > 0 && (
          <p className="rounded-[10px] bg-danger-soft px-3 py-2 text-[12px] leading-[17px] text-danger">
            Same time as “{session.clashes_with[0].title}”, which you registered for
          </p>
        )}
        <div className="flex flex-wrap gap-1.5">
          {session.tags.slice(0, 3).map((t) => (
            <span key={t} className="rounded-md bg-chip px-2 py-[3px] text-xs font-medium text-muted">{t}</span>
          ))}
        </div>
        <div className="mt-auto h-px bg-line" />
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5 text-[13px] text-muted">
            <Icon src={icons.users} size={14} />{session.seats_text}
          </span>
          <button type="button" onClick={onRegister} disabled={registered || full}
            className={`rounded-[10px] px-4 py-2 text-[13px] font-semibold text-white ${registered ? "bg-success" : full ? "bg-muted" : "bg-brand hover:bg-brand-hover"}`}>
            {registered ? "Registered ✓" : full ? "Full" : registerLabel(session)}
          </button>
        </div>
      </div>
    </article>
  );
}
