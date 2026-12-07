// Route registry: every file named src/routes/<name>.routes.jsx is loaded automatically.
// Each workstream owns its own file, so adding a page never edits App.jsx or TopNav.jsx and
// parallel feature branches do not conflict there.
//
// An entry:  { path: "schedule", element: <MySchedule />, roles: ["attendee"],
//              nav: { label: "My Schedule", order: 30 } }      // nav is optional
// Nav order bands: 10-49 Module 1 (attendee experience), 50-79 Module 2 (crowd & venue),
// 80-99 shared foundation; organizer/admin pages use 10+ in their own menus.
const modules = import.meta.glob("./*.routes.jsx", { eager: true });

export const ROUTES = Object.entries(modules)
  .sort(([a], [b]) => a.localeCompare(b))
  .flatMap(([, m]) => m.default);

if (import.meta.env.DEV) {
  const seen = new Map();
  for (const r of ROUTES) {
    if (seen.has(r.path)) throw new Error(`Route "${r.path}" is defined twice (src/routes/*.routes.jsx)`);
    seen.set(r.path, true);
  }
}

/** [[to, label], ...] for the top navigation of one role, in nav order. */
export function navLinks(role) {
  return ROUTES.filter((r) => r.nav && r.roles.includes(role))
    .sort((a, b) => a.nav.order - b.nav.order)
    .map((r) => [`/${r.path}`, r.nav.label]);
}
