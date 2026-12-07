// The bell: real notifications created by real actions (session cancelled or
// moved, connection request, organizer approved, event removed ...).
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import { Icon, icons } from "./icons.jsx";

const POLL_MS = 30_000;

function ago(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export default function NotificationBell() {
  const navigate = useNavigate();
  const [data, setData] = useState({ unread: 0, items: [] });
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  const load = useCallback(() => api("/api/notifications").then(setData).catch(() => {}), []);

  useEffect(() => {
    load();
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  useEffect(() => {
    const close = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const openItem = async (n) => {
    if (!n.read) await api(`/api/notifications/${n.id}/read`, { method: "POST" }).catch(() => {});
    setOpen(false);
    load();
    if (n.link) navigate(n.link);
  };
  const readAll = async () => {
    await api("/api/notifications/read-all", { method: "POST" }).catch(() => {});
    load();
  };

  return (
    <div className="relative" ref={ref}>
      <button type="button" aria-label={`Notifications (${data.unread} unread)`}
        onClick={() => { setOpen((o) => !o); if (!open) load(); }}
        className="relative rounded-md p-1 hover:bg-canvas">
        <Icon src={icons.bell} size={20} />
        {data.unread > 0 && (
          <span className="absolute -right-1 -top-1 flex min-w-[18px] items-center justify-center rounded-full bg-danger px-1 text-[10px] font-bold leading-[18px] text-white">
            {data.unread > 9 ? "9+" : data.unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-[360px] overflow-hidden rounded-xl border border-line bg-white shadow-lg">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <p className="text-sm font-semibold text-ink">Notifications</p>
            {data.unread > 0 && (
              <button type="button" onClick={readAll} className="text-xs font-semibold text-brand">Mark all as read</button>
            )}
          </div>
          <div className="max-h-[420px] overflow-y-auto">
            {data.items.length === 0 && <p className="px-4 py-6 text-center text-sm text-muted">No notifications yet.</p>}
            {data.items.map((n) => (
              <button key={n.id} type="button" onClick={() => openItem(n)}
                className={`flex w-full flex-col gap-0.5 border-b border-line px-4 py-3 text-left last:border-0 hover:bg-canvas ${n.read ? "" : "bg-brand-soft/60"}`}>
                <span className="flex items-start gap-2 text-[13px] font-semibold text-ink">
                  {!n.read && <span className="mt-1.5 size-2 shrink-0 rounded-full bg-brand" />}
                  {n.title}
                </span>
                {n.body && <span className="text-xs text-muted">{n.body}</span>}
                <span className="text-[11px] text-muted">{ago(n.created_at)}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
