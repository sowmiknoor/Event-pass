import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { api } from "../api/client.js";
import { DASHBOARD_BY_ROLE, useAuth } from "../auth/AuthContext.jsx";
import { Card } from "../components/ui.jsx";

const ROLES = [
  ["Attendee", "Discover sessions, get recommendations, build a schedule, buy tickets and network."],
  ["Organizer", "Create events and sessions, configure rooms, monitor occupancy and handle disruptions."],
  ["Gate staff", "Scan QR tickets and record room check-ins with capacity warnings."],
  ["Administrator", "Verify organizers, manage permissions, moderate listings and review audit logs."],
];

export default function Home() {
  const { user } = useAuth();
  const [health, setHealth] = useState(null);

  useEffect(() => {
    api("/api/health").then(setHealth).catch(() => setHealth({ status: "unreachable" }));
  }, []);

  if (user) return <Navigate to={DASHBOARD_BY_ROLE[user.role]} replace />;

  return (
    <div className="flex flex-col gap-10">
      <section className="flex flex-col items-start gap-4">
        <p className="text-xs font-semibold text-brand">University festivals · conferences · workshops</p>
        <h1 className="max-w-3xl text-[40px] font-bold leading-[48px] text-ink">
          Find the sessions that matter to you, and run events that flow.
        </h1>
        <p className="max-w-2xl text-[15px] text-muted">
          EventPass recommends sessions, builds conflict-free schedules, estimates room occupancy and helps organizers
          make decisions.
        </p>
        <div className="flex gap-3">
          <Link to="/register" className="rounded-[10px] bg-brand px-5 py-2.5 text-sm font-semibold text-white hover:bg-brand-hover">Get started</Link>
          <Link to="/login" className="rounded-[10px] border border-line bg-white px-5 py-2.5 text-sm font-semibold text-ink">Log in</Link>
        </div>
      </section>
      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {ROLES.map(([role, text]) => (
          <Card key={role} className="p-5">
            <h2 className="font-semibold text-ink">{role}</h2>
            <p className="mt-1 text-sm text-muted">{text}</p>
          </Card>
        ))}
      </section>
      {health && (
        <p className="text-xs text-muted">
          API {health.status}{health.database ? ` · database ${health.database}` : ""}
        </p>
      )}
    </div>
  );
}
