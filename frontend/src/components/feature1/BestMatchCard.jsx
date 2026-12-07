// Figma frame "Top Pick Card" (2:103): score panel + explanation + breakdown.
import { Icon, icons } from "../icons.jsx";
import { Button, Pill } from "../ui.jsx";
import { registerLabel } from "../EventCard.jsx";
import ScoreWorking from "./ScoreWorking.jsx";

function ScoreBar({ label, value }) {
  return (
    <div className="flex flex-col gap-[5px]">
      <div className="flex justify-between text-xs">
        <span className="text-muted">{label}</span>
        <span className="font-semibold text-ink">{value}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-[3px] bg-chip">
        <div className="h-full rounded-[3px] bg-brand" style={{ width: `${value}%` }} />
      </div>
    </div>
  );
}

export default function BestMatchCard({ session, registered, scheduled, onRegister, onSchedule, onOpen }) {
  const b = session.score_breakdown;
  const full = session.seats_left === 0;
  return (
    <article className="flex flex-col overflow-hidden rounded-xl border border-line bg-white md:flex-row">
      <div className="flex shrink-0 flex-col justify-center gap-1.5 bg-brand p-8 text-white md:w-[340px]">
        <p className="text-xs font-semibold">Match Score</p>
        <p className="text-[64px] font-bold leading-[72px]">{session.match_score}%</p>
        <p className="text-sm">out of 100</p>
      </div>

      <div className="flex min-w-0 flex-1 flex-col gap-3.5 px-8 py-7">
        <div className="flex flex-wrap gap-2">
          <Pill>{session.type}</Pill>
          {session.seat_label !== "Open" && <Pill tone="warning">{session.seat_label}</Pill>}
        </div>
        <p className="-mb-2 text-xs font-semibold text-brand">Session · {session.event_title}</p>
        <h3 className="text-2xl font-bold leading-8 text-ink">{session.title}</h3>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-muted">
          <span className="flex items-center gap-1.5"><Icon src={icons.clockLg} size={15} />{session.time_label}</span>
          {session.room && <span className="flex items-center gap-1.5"><Icon src={icons.pinLg} size={15} />{session.room}</span>}
          {session.speakers.length > 0 && (
            <span className="flex items-center gap-1.5"><Icon src={icons.mic} size={15} />{session.speakers.join(", ")}</span>
          )}
          <span className="flex items-center gap-1.5">
            <Icon src={icons.usersLg} size={15} />{session.registered} / {session.capacity} registered
          </span>
        </div>

        <div className="flex flex-col gap-6 lg:flex-row">
          <div className="flex min-w-0 flex-1 flex-col gap-2.5">
            <p className="text-[13px] font-semibold text-brand-ink">Why recommended:</p>
            <div className="flex flex-wrap gap-1.5">
              {session.matched_interests.map((m) => (
                <span key={m} className="flex items-center gap-1 rounded-full bg-success-soft px-2.5 py-1 text-xs font-medium text-success">
                  <Icon src={icons.checkGreenSm} size={12} />{m}
                </span>
              ))}
              {(session.matched_skills || []).map((m) => (
                <span key={`skill-${m}`} className="flex items-center gap-1 rounded-full bg-brand-soft px-2.5 py-1 text-xs font-medium text-brand">
                  Skill: {m}
                </span>
              ))}
            </div>
            <p className="text-[13px] leading-[19px] text-muted">{session.why_long}</p>
            {!registered && session.clashes_with?.length > 0 && (
              <p className="text-[13px] font-medium text-danger">
                Same time as “{session.clashes_with[0].title}”, which you registered for.
              </p>
            )}
          </div>
          <div className="flex w-full flex-col gap-2.5 lg:w-[300px]">
            <ScoreBar label="Interest match" value={b.interest_match} />
            <ScoreBar label="Topic area" value={b.category} />
            <ScoreBar label="Views/Saves" value={b.views_saves} />
            <ScoreWorking session={session} />
          </div>
        </div>

        <div className="flex flex-wrap gap-3 pt-1">
          <Button onClick={onRegister} disabled={registered || full} className={registered ? "!bg-success" : ""}>
            {registered ? "Registered ✓" : full ? "Full" : registerLabel(session)}
          </Button>
          <Button variant="secondary" icon={icons.calendar} onClick={onSchedule} disabled={scheduled}>
            {scheduled ? "In Your Schedule" : "Add to Schedule"}
          </Button>
          <Button variant="secondary" onClick={onOpen}>Details</Button>
        </div>
      </div>
    </article>
  );
}
