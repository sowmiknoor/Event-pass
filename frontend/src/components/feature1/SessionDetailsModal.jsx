// "Details" view for a session. Opening it records a *view* interaction,
// which feeds the Views/Saves part of the match score.
import { useEffect } from "react";
import ScoreWorking from "./ScoreWorking.jsx";
import { interestsApi } from "../../api/endpoints.js";
import { coverColor, registerLabel } from "../EventCard.jsx";
import { Icon, icons } from "../icons.jsx";
import { Button, CloseButton, Modal, Pill } from "../ui.jsx";

export default function SessionDetailsModal({ attendeeId, session, registered, scheduled, onRegister, onUnregister, onSchedule, onClose }) {
  useEffect(() => {
    interestsApi.interact(attendeeId, session.session_id, "view").catch(() => {});
  }, [attendeeId, session.session_id]);

  const full = session.seats_left === 0;
  return (
    <Modal onClose={onClose} width="max-w-[640px]">
      <div className="h-24 rounded-t-[14px]" style={{ backgroundColor: coverColor(session.session_id) }} />
      <div className="flex flex-col gap-4 px-8 py-6">
        <div className="flex items-start justify-between gap-4">
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap gap-2">
              <Pill>{session.type}</Pill>
              {session.category && <Pill tone="neutral">{session.category}</Pill>}
              {session.seat_label !== "Open" && <Pill tone="warning">{session.seat_label}</Pill>}
            </div>
            <h2 className="text-2xl font-bold leading-8 text-ink">{session.title}</h2>
            <p className="text-[13px] font-semibold text-brand">{session.event_title}</p>
          </div>
          <CloseButton onClick={onClose} />
        </div>

        <ul className="grid gap-2 text-sm text-muted sm:grid-cols-2">
          <li className="flex items-center gap-2"><Icon src={icons.clockLg} size={15} />{session.date_label} · {session.time_label}</li>
          {session.room && <li className="flex items-center gap-2"><Icon src={icons.pinLg} size={15} />{session.room}</li>}
          {session.speakers.length > 0 && (
            <li className="flex items-center gap-2"><Icon src={icons.mic} size={15} />{session.speakers.join(", ")}</li>
          )}
          <li className="flex items-center gap-2"><Icon src={icons.usersLg} size={15} />{session.seats_text}</li>
        </ul>

        {session.description && <p className="text-sm leading-6 text-ink">{session.description}</p>}
        {session.why && <p className="rounded-[10px] bg-brand-soft px-3 py-2.5 text-[13px] text-brand-ink">{session.why}</p>}
        {session.score_explained && (
          <div className="flex flex-col gap-1">
            <p className="text-xs font-semibold text-ink">How the {session.match_score}% match is calculated</p>
            <ScoreWorking session={session} />
          </div>
        )}

        <div className="flex flex-wrap gap-1.5">
          {session.tags.map((t) => (
            <span key={t} className="rounded-md bg-chip px-2 py-[3px] text-xs font-medium text-muted">{t}</span>
          ))}
        </div>

        <div className="flex flex-wrap gap-3 border-t border-line pt-4">
          <Button onClick={onRegister} disabled={registered || full} className={registered ? "!bg-success" : ""}>
            {registered ? "Registered ✓" : full ? "Full" : registerLabel(session)}
          </Button>
          <Button variant="secondary" icon={icons.calendar} onClick={onSchedule} disabled={scheduled}>
            {scheduled ? "In Your Schedule" : "Add to Schedule"}
          </Button>
          {registered && onUnregister && (
            <Button variant="danger" onClick={onUnregister}>Cancel registration</Button>
          )}
        </div>
      </div>
    </Modal>
  );
}
