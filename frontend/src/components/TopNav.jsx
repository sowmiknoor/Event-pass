// Top navigation from the Figma "Top Nav" frame. Links come from the route registry
// (src/routes/*.routes.jsx entries with a `nav`), so features add their own menu items.
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, useNavigate, useSearchParams } from "react-router-dom";
import { DASHBOARD_BY_ROLE, useAuth } from "../auth/AuthContext.jsx";
import { Icon, icons } from "./icons.jsx";
import NotificationBell from "./NotificationBell.jsx";
import { navLinks } from "../routes/registry.js";

const initials = (name = "") =>
  name.split(" ").filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");

export default function TopNav() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [query, setQuery] = useState(params.get("q") || "");
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    const close = (e) => menuRef.current && !menuRef.current.contains(e.target) && setMenuOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const search = (e) => {
    e.preventDefault();
    navigate(query.trim() ? `/discover?q=${encodeURIComponent(query.trim())}` : "/discover");
  };

  return (
    <header className="sticky top-0 z-40 border-b border-line bg-white">
      <div className="flex h-[72px] items-center justify-between gap-6 px-6 lg:px-10">
        <div className="flex items-center gap-10">
          <Link to={user ? DASHBOARD_BY_ROLE[user.role] : "/"} className="flex items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-lg bg-brand text-base font-bold text-white">E</span>
            <span className="text-lg font-bold text-ink">EventPass</span>
          </Link>
          {user && (
            <nav className="hidden gap-1 md:flex">
              {navLinks(user.role).map(([to, label]) => (
                <NavLink key={to} to={to}
                  className={({ isActive }) => `rounded-lg px-3.5 py-2 text-sm ${
                    isActive ? "bg-brand-soft font-semibold text-brand" : "font-medium text-muted hover:text-ink"}`}>
                  {label}
                </NavLink>
              ))}
            </nav>
          )}
        </div>

        {user ? (
          <div className="flex items-center gap-4">
            {user.role === "attendee" && (
              <form onSubmit={search}
                className="hidden h-10 w-[320px] items-center gap-2 rounded-[10px] border border-line bg-canvas px-3 lg:flex">
                <Icon src={icons.search} size={16} />
                <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search events"
                  className="w-full bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none" />
              </form>
            )}
            <NotificationBell />
            <div className="relative" ref={menuRef}>
              <button type="button" onClick={() => setMenuOpen((o) => !o)} aria-label="Account menu"
                className="flex size-9 items-center justify-center rounded-full bg-brand-tint text-[13px] font-semibold text-brand">
                {initials(user.name)}
              </button>
              {menuOpen && (
                <div className="absolute right-0 mt-2 w-56 rounded-xl border border-line bg-white p-2 shadow-lg">
                  <p className="px-3 pt-2 text-sm font-semibold text-ink">{user.name}</p>
                  <p className="px-3 pb-2 text-xs text-muted">{user.email} · {user.role.replace("_", " ")}</p>
                  <button type="button" onClick={() => { logout(); navigate("/login"); }}
                    className="w-full rounded-lg px-3 py-2 text-left text-sm text-ink hover:bg-canvas">
                    Log out
                  </button>
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-3 text-sm">
            <Link to="/login" className="font-medium text-muted hover:text-ink">Log in</Link>
            <Link to="/register" className="rounded-[10px] bg-brand px-4 py-2 font-semibold text-white hover:bg-brand-hover">
              Sign up
            </Link>
          </div>
        )}
      </div>
      {/* Small screens: the same links in a scrollable row, so they are never hidden */}
      {user && (
        <nav className="flex gap-1 overflow-x-auto border-t border-line px-4 py-2 md:hidden">
          {navLinks(user.role).map(([to, label]) => (
            <NavLink key={to} to={to}
              className={({ isActive }) => `shrink-0 rounded-lg px-3 py-1.5 text-sm ${
                isActive ? "bg-brand-soft font-semibold text-brand" : "font-medium text-muted hover:text-ink"}`}>
              {label}
            </NavLink>
          ))}
        </nav>
      )}
    </header>
  );
}
