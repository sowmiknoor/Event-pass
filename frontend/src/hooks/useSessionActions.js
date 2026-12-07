// Register / Add-to-schedule state shared by every attendee screen that shows
// session cards (Discover now; My Schedule, dashboard and recovery later).
import { useCallback, useEffect, useState } from "react";
import { scheduleApi, sessionsApi } from "../api/endpoints.js";
import { useToast } from "../components/ui.jsx";

export default function useSessionActions(attendeeId) {
  const toast = useToast();
  const [registered, setRegistered] = useState(new Set());
  const [scheduled, setScheduled] = useState(new Set());
  // Latest server copy of sessions changed here (real registered count / seats left).
  const [live, setLive] = useState({});

  useEffect(() => {
    if (!attendeeId) return;
    sessionsApi.mine(attendeeId).then((r) => setRegistered(new Set(r.map((s) => s.session_id)))).catch(() => {});
    scheduleApi.view(attendeeId).then((r) => setScheduled(new Set(r.items.map((s) => s.session_id)))).catch(() => {});
  }, [attendeeId]);

  const register = useCallback(async (session) => {
    try {
      const fresh = await sessionsApi.register(session.session_id);
      setRegistered((s) => new Set(s).add(session.session_id));
      setScheduled((s) => new Set(s).add(session.session_id));   // registering adds it to the schedule
      setLive((l) => ({ ...l, [session.session_id]: fresh }));
      toast(`Registered for “${session.title}”`);
    } catch (e) {
      toast(e.message, "error");
    }
  }, [toast]);

  const unregister = useCallback(async (session) => {
    try {
      await sessionsApi.unregister(session.session_id);
      setRegistered((s) => { const n = new Set(s); n.delete(session.session_id); return n; });
      // The server drops it from the schedule too if it was only there because of the registration.
      scheduleApi.view(attendeeId).then((r) => setScheduled(new Set(r.items.map((x) => x.session_id)))).catch(() => {});
      const fresh = await sessionsApi.get(session.session_id).catch(() => null);
      if (fresh) setLive((l) => ({ ...l, [session.session_id]: fresh }));
      toast(`Registration for “${session.title}” cancelled`);
    } catch (e) {
      toast(e.message, "error");
    }
  }, [attendeeId, toast]);

  const schedule = useCallback(async (session) => {
    try {
      const res = await scheduleApi.add(attendeeId, session.session_id);
      setScheduled((s) => new Set(s).add(session.session_id));
      if (res.conflicts_with.length) {
        // Feature 2 link: tell the attendee right away that the optimizer has work to do.
        toast(`Added - overlaps with “${res.conflicts_with[0].title}”. Open My Schedule to optimize.`, "warning");
      } else {
        toast(`Added “${session.title}” to your schedule`);
      }
    } catch (e) {
      toast(e.message, "error");
    }
  }, [attendeeId, toast]);

  // Merge the live counts over a card from any list (recommendation, popular, featured ...).
  const withLive = useCallback((session) => {
    const fresh = live[session.session_id];
    if (!fresh) return session;
    const { registered: count, capacity, seats_left, seat_label, seats_text } = fresh;
    return { ...session, registered: count, capacity, seats_left, seat_label, seats_text };
  }, [live]);

  return { registered, scheduled, register, unregister, schedule, withLive, setRegistered, setScheduled };
}
