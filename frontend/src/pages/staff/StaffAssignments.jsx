// Gate staff home. QR ticket scanning and Feature 8 room check-ins plug in here.
import { useEffect, useState } from "react";
import { staffApi } from "../../api/endpoints.js";
import { Card, ErrorBox, Pill, Spinner } from "../../components/ui.jsx";
import { fmtDate } from "../organizer/OrganizerEvents.jsx";

export default function StaffAssignments() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { staffApi.assignments().then(setItems).catch((e) => setError(e.message)); }, []);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!items) return <Spinner />;
  return (
    <div className="flex flex-col gap-7">
      <div className="flex flex-col gap-1.5">
        <p className="text-xs font-semibold text-brand">Gate staff</p>
        <h1 className="text-[30px] font-bold leading-[38px] text-ink">My Assignments</h1>
        <p className="text-[15px] text-muted">Ticket scanning and room check-ins open here on event day.</p>
      </div>
      {items.length === 0 && <Card className="p-10 text-center text-sm text-muted">You are not assigned to any event yet.</Card>}
      {items.map((a) => (
        <Card key={a.event_id} className="flex flex-col gap-3 p-6">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-lg font-semibold">{a.title}</h2>
            {a.duty && <Pill>{a.duty}</Pill>}
            <Pill tone="neutral">{a.status}</Pill>
          </div>
          <p className="text-sm text-muted">{fmtDate(a.starts_at, a.timezone)} – {fmtDate(a.ends_at, a.timezone)}{a.venue ? ` · ${a.venue}` : ""}</p>
          <div className="flex flex-wrap gap-2">
            {a.rooms.map((r) => <span key={r.id} className="rounded-md bg-chip px-2 py-1 text-xs text-muted">{r.name} · {r.capacity}</span>)}
          </div>
        </Card>
      ))}
    </div>
  );
}
