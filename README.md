# EventPass

A web platform for multi-session events such as university festivals, conferences and workshops. It covers session recommendations, conflict-free schedules, opt-in networking, room occupancy estimates, entry slots, indoor routing, and organizer decision support.

CSE471 Group 1, Section 1, Fall 2026.

| Layer | Stack |
|---|---|
| Frontend | React 19, Vite, Tailwind CSS v4, React Router |
| Backend | Python 3.12+, FastAPI, Pydantic v2 |
| Database | PostgreSQL, SQLAlchemy 2.0, Alembic |
| Algorithms / ML | NetworkX, scikit-learn, NumPy, pandas |
| External APIs | Google Maps Platform, Gemini, SSLCommerz (all optional in development) |
| Deployment | Vercel (frontend), Render (backend + database) |

## Quick start

You need Python 3.12+, Node 20+, and PostgreSQL (Postgres.app, Homebrew, or `docker compose up -d`).

```bash
./scripts/setup.sh   # venv, deps, .env files, databases, migrations, demo data
./scripts/dev.sh     # API on :1269 and React app on :5173
```

- App: http://localhost:5173
- API docs (Swagger): http://127.0.0.1:1269/docs

### Starting data: setup only, no fake activity (password `password123`)

`python seed.py` (in `backend/`) resets the database to the interest catalog and the accounts below. It creates **no events**: no events, sessions, registrations, views/saves, approvals or attendance history. `python seed.py --bare` creates just the admin account and the interest catalog, which suits a real deployment.

| id | email | role | starts with |
|---|---|---|---|
| 1 | rahim@eventpass.dev | attendee | no interests, no registrations |
| 2 | nadia@eventpass.dev | attendee | no interests, no registrations |
| 3 | ayesha@eventpass.dev | organizer (pending) | waiting for admin approval |
| 4 | staff@eventpass.dev | gate staff | not linked to an event until an organizer assigns them |
| 5 | admin@eventpass.dev | administrator | full access |
| 6 | tanvir@eventpass.dev | organizer (pending) | waiting for admin approval |

**Attendees only see admin-approved events.** An event shows up on Discover, the catalog and the schedule builder only when all of these hold:
- it is published;
- an administrator approved it (`events.approved_by_id` / `approved_at`, set only by `POST /api/admin/events/{id}/approve` and cleared when the event is unpublished, revoked, cancelled or removed);
- its organizer is active and was approved by an administrator.

The rule lives in `services/sessions.listed_event_clause()` / `is_listed()`. A row marked "published" by a script, with no approval record, stays hidden.

### Realistic activity: `python populate.py`

After `seed.py`, run `python populate.py` (in `backend/`) to fill the app through the **real API**. Every row goes through the same validation, audit log and notifications as a click in the app:
- **10 organizations** sign up, verify their email and are approved by the admin.
- Each creates **2 events** (20 in all). Every event has a venue, 3 rooms, 5 interest-tagged sessions and a gate staff member, and is submitted by its organizer and approved by the admin.
- **200 attendees** sign up, verify, pick interests and skills, and browse their recommendations. They then register for about 650 sessions in total. Seat limits apply, and nobody registers for two overlapping sessions.

Logins use password `password123`:
- organizers: `<organization>@org.eventpass.dev`, for example `dhaka-ai-society@org.eventpass.dev`
- attendees: `<first>.<last>.<n>@attendee.eventpass.dev`; the Admin Console → Users tab lists them

The data is fictional and reproducible (fixed random seed). The script refuses to run twice on the same database. It also opts about 45% of the attendees into networking, with bios written from their own interests and skills, and has them send connection requests to their best live matches. `python populate.py --networking` runs only this step, for a database populated before it existed.

### Checking every number: `python audit_counts.py`

This is a read-only audit. It asks the API for every number the app shows, then recomputes each one **independently from the raw tables**, with its own SQL and its own implementation of the scoring formulas. It prints `OK` or `FAIL` for each area:
- session seats and labels
- event, organizer and admin counts
- admin attendee lists and per-user registration counts
- every Feature 1 match score and its breakdown
- recommendation lists and type counts
- popular and featured sessions
- My Schedule summaries and scores
- networking scores and connection tabs
- notification badges
- integrity checks: capacity, duplicate registrations, registrations on hidden events

`tests/test_zz_independent_audit.py` runs it over the test database at the end of every `pytest` run.

**Rules that keep the numbers meaningful**
- Registrations count only on sessions that are not cancelled. Attendee, organizer and admin screens share one count (`services/sessions.event_registration_stats`).
- You cannot register for a session that has ended, or for one that overlaps another of your registrations, in any event. Discover flags sessions that clash with your registrations. Registering again after cancelling is dated now, so "this week" counts stay true.
- Networking scores are computed live on every screen, with text weights learned from the whole opted-in pool, so a pair gets the same score everywhere. Cancelled sessions don't count as shared.
- Lists with equal start times use the id as a tie-break, so their order never reshuffles.

To try it:
1. As admin, approve Ayesha.
2. As Ayesha, create an event with rooms and sessions tagged with interests, then submit it.
3. As admin, approve the event.
4. As Rahim, pick interests and register for a session. The count goes from 0 to 1 at once, and Nadia's "Popular Sessions" then lists that session with "1 person has registered".

## System users and responsibilities

| Role | Responsibilities in the app |
|---|---|
| Attendee | Registers with name, email, phone and password, verifies their email, picks interests, gets recommendations, registers for sessions, saves sessions to a schedule |
| Organizer | Signs up with organization details and starts as **pending**. Once approved: creates events, rooms and sessions (tagged with interests), publishes events, creates gate staff accounts linked to an event, cancels or moves sessions |
| Gate staff | Account is created by an organizer and linked to an event. Sees assigned events; ticket scanning and room check-ins come with Feature 8 |
| Administrator | Approves or rejects organizers, activates or deactivates users and changes roles, edits the role-to-permission matrix, removes or restores event listings, reads the audit log |

**Permissions, not roles.** Every protected endpoint checks a permission key, for example `require_permission("events:manage")`. The keys are listed in [backend/app/core/permissions.py](backend/app/core/permissions.py), and an administrator can change which role holds which key in the Admin Console. Administrators always hold every key. Organizers must also be approved before any organizer permission takes effect.

**Authentication.** The frontend sends `Authorization: Bearer <token>`. In development, Postman and Swagger can send `X-User-Id: <id>` instead. Note that the Feature 1 attendee endpoints now need this header, for example `X-User-Id: 1`. The header is turned off in production.

**Audit log.** Approvals, role and permission changes, moderation, event, session and staff changes, and registrations are recorded through `services/audit.record(...)`.

## How the features connect

The software is built one feature at a time. Three shared pieces let each new feature plug into the existing ones without rewriting them.

1. **Domain events** ([backend/app/core/events.py](backend/app/core/events.py)). Features emit events after they commit, and other features subscribe to them:

   | Event | Emitted by | Planned subscribers |
   |---|---|---|
   | `registration.created/cancelled` | session registration | F5 occupancy recalculation, F9 forecasts |
   | `session.cancelled`, `session.updated (moved=True)` | organizer | F10 disruption recovery, F2 re-check timetables |
   | `interests.updated` | Feature 1 | F3 networking match vectors, F4 dashboard |
   | `interaction.recorded`, `schedule.item_added/removed` | Features 1 and 2 | F4 dashboard |
   | `event.published/removed`, `organizer.reviewed`, `user.registered` | organizer, admin, auth | notifications (later) |

   ```python
   from app.core.events import DomainEvent, subscribe

   @subscribe(DomainEvent.SESSION_CANCELLED)
   def plan_recovery(session_id: int, event_id: int, **_): ...
   ```

2. **Shared services.**
   - `services/sessions.py` builds the standard session card (time label, seats, tags) returned by every feature.
   - `services/recommender.score_sessions()` holds the Feature 1 scoring. Feature 2 uses it as the scheduling weight, Feature 4 for the dashboard, and Feature 10 to rank replacement sessions.

3. **Hooks already in place.**
   - Each Feature 2 schedule item stores its Feature 1 match as `preference_score`.
   - `catalog.ensure_event_access()` is where the ticket check goes.
   - `staff.assigned_event()` guards Feature 8 check-ins.
   - `organizer.owned_event()` guards the Feature 5–12 organizer endpoints.
   - The frontend has `EventCard`, `InterestChip` and `useSessionActions` ready to reuse.

**Adding a feature** (team workflow, branches and file ownership: see [CONTRIBUTING.md](CONTRIBUTING.md)):
1. Create `backend/app/api/routes/featureN_<name>.py` with `router = APIRouter(...)`. It is mounted automatically, with no edit to `app/main.py`.
2. Guard each endpoint with `require_permission(...)`. For a new permission key, add it to **your module's block** in `permissions.py`, plus a migration that inserts the default.
3. Put the frontend API calls in your own `frontend/src/api/<module>.js`.
4. Add pages under `frontend/src/pages/<module>/` and register them in `frontend/src/routes/<module>.routes.jsx`. That file is loaded automatically and its `nav` entries appear in the top menu, so `App.jsx` and `TopNav.jsx` stay untouched.

## Feature 1: Interest-Based Event Experience Recommender (done)

Built from the Figma file *EventPass — Feature 1 & Feature 5*, page "module 1 Feature 1":
- **Discover** (`2:2`): interest strip, type tabs, day and sort filters, Best Match card with score breakdown, and the recommendation grid.
- **Discover with no interest** (`4:269`): personalise banner plus popular and featured events.
- **Interest picker** (`4:593`): grouped, searchable, minimum 3 topics.

`match = 0.5 × interest match + 0.3 × category + 0.2 × views/saves`

| Part | How it is measured |
|---|---|
| Interest match | Your interests the session covers ÷ your interests. "2 of your 3 interests" = 67%. Each of your skills the session uses adds 15%. |
| Topic area ("category") | The session's topics that are in your interest areas ÷ its topics, for example "2 of its 2 topics". An untagged session uses its category label. |
| Views/saves | Each distinct session you viewed gives its topics 1 point; each one you saved or registered for gives 3. Reopening a session adds nothing. A topic is full at 6 points, and the score is the average over the session's topics, for example "Cloud & DevOps 6/6 pts". |

The total is computed from the rounded parts with half-up rounding, so the working shown on every card (for example `0.5 × 67 + 0.3 × 100 + 0.2 × 92 = 82`) is exact and can be checked by hand. `audit_counts.py` recomputes every score in integer arithmetic and checks every explanation text.

**Real time:** every time-based value is computed from the current time on each request, including countdowns, "happening now", seats left, reminders, the dashboard order and the hiding of stale notices. Open pages re-fetch every minute and whenever you return to the tab, and on-screen countdowns update every 30 seconds between fetches (`hooks/useLive.js`).

- **Skills:** attendees can add skills in the interest picker. These are the same skills as in their Feature 3 networking profile. Each skill the session uses (named in its title, description or tags) adds 0.15 to the interest match, and the explanation says "uses your Python skill".
- **Minimum interests:** attendees must keep at least 3 interests.

- Opening "Details" records a view.
- "Add to Schedule" records a save.
- Sessions the attendee already registered for, and full sessions (closed to registration), are left out.
- Registering for a session counts as the strongest interest signal (3 points, like a save).

| # | Endpoint (same as the Postman collection) |
|---|---|
| 1 | `GET /api/interests?search=` |
| 2 | `GET /api/attendees/{id}/interests` |
| 3 | `PUT /api/attendees/{id}/interests` `{"interest_ids": [...]}` (minimum 3) |
| 4 | `POST /api/attendees/{id}/interests` `{"interest_id": n}` |
| 5 | `DELETE /api/attendees/{id}/interests/{interest_id}` |
| 6 | `POST /api/attendees/{id}/interactions` `{"session_id": n, "kind": "view" or "save"}` |
| 7 | `GET /api/attendees/{id}/recommendations?type=&day=&sort=best_match or time or popular&q=&limit=` |
| 8 | `GET /api/sessions/discover?section=popular or featured&limit=` |

## Feature 2: Conflict-Free Smart Schedule Builder (done)

Sessions get into the schedule in two ways: **Add to Schedule** on Discover (Feature 1), or by **registering**, which adds them automatically and locks them.

**Optimize** runs weighted interval scheduling in [services/scheduler.py](backend/app/services/scheduler.py):
- It picks the set of non-overlapping sessions with the highest total score.
- Each session's score is its live Feature 1 match.
- Registered sessions are always kept.
- An optional break between sessions (for walking time) is supported.
- Every left-out session gets a reason, for example "Clashes with “X”, which you registered for".

**Keeping the timetable up to date:**
- A session added after optimizing joins the timetable if it fits.
- Registering for a clashing session rebuilds the timetable automatically.
- A cancelled session leaves everyone's timetable.

**Fill your free time** suggests Feature 1 recommendations that don't clash with your timetable.

| Endpoint | |
|---|---|
| `GET /api/attendees/{id}/schedule?min_gap_minutes=` | items with live conflicts, timetable flags, summary |
| `POST /api/attendees/{id}/schedule` `{"session_id"}` | add; returns `conflicts_with` |
| `DELETE /api/attendees/{id}/schedule/{session_id}` | remove (409 if registered) |
| `POST /api/attendees/{id}/schedule/optimize` `{"min_gap_minutes"}` | build the timetable; returns `dropped` with reasons |
| `GET /api/attendees/{id}/schedule/suggestions` | Feature 1 recommendations that fit free time |

**Your priorities (manual override):** every saved session has a priority you set in My Schedule.
- **Must attend:** always kept, like a registration.
- **High:** counts ×2.
- **Normal:** counts ×1.
- **Low:** counts ×½.

The optimizer's weight is the session's match score × your priority. Changing a priority rebuilds an existing timetable at once (`PATCH /api/attendees/{id}/schedule/{session_id}` `{"priority": "must"|"high"|"normal"|"low"}`).

**Full sessions:** a full session you aren't registered for can't be attended. It's left out of the timetable and the conflict count, with the reason "Fully booked", and it's never suggested.

## Feature 3: AI-Powered Attendee Networking Matcher (done)

**Opt-in only.** Attendees fill in a headline, bio, skills, goals and LinkedIn link. Their Feature 1 interests are included automatically.

**Matching (machine learning, scikit-learn)** in [services/networking.py](backend/app/services/networking.py):

`match = 0.60 × profile cosine + 0.15 × bio text (TF-IDF) cosine + 0.15 × complementary goals + 0.10 × shared sessions`

- **Profile cosine:** each attendee is a vector of their interests, skills and goals, compared with cosine similarity.
- **Bio text (TF-IDF):** headline and bio become TF-IDF vectors (single words and two-word phrases, English stop words removed). People who write about the same topics match even with no shared tags. The card shows **"You both mention: …"** with the key phrases.
- **Complementary goals:** for example mentor ↔ mentee, or hiring ↔ job seeking.
- **Shared sessions:** sessions both attendees saved or registered for in Feature 2.
- Every match explains itself.

**AI icebreakers (Gemini)** in [services/icebreaker.py](backend/app/services/icebreaker.py): **Suggest an icebreaker** on a match card returns why you match and a first message, and **Use this message** puts it into the connection note.
- **With a key:** if `GEMINI_API_KEY` is set (free key from https://aistudio.google.com/apikey), Gemini writes it in JSON mode, with an instruction to use only the facts given. Identical inputs are cached.
- **Without a key, or if Gemini errors or returns unusable output:** a template built from the same shared facts.
- **Ranking never depends on Gemini.** Gemini only writes the words.
- **Data sent to Gemini:** first names, headlines, skills, goals and shared interests, phrases and sessions. Never emails, phone numbers, LinkedIn links or bio text.

**Privacy:**
- People who haven't opted in never appear in matches.
- You must opt in yourself to see matches.
- Email and LinkedIn are shared only after a connection is accepted.

| Endpoint | |
|---|---|
| `GET / PUT /api/attendees/{id}/networking/profile` | opt in or out, headline, bio, skills, goals, LinkedIn |
| `GET /api/attendees/{id}/networking/matches` | ranked, explained matches (opted-in users only) |
| `GET /api/attendees/{id}/networking/matches/{other}/icebreaker` | why you match + suggested opener (`source`: `gemini` or `template`) |
| `GET /api/attendees/{id}/connections` | incoming, outgoing, connected (contact details only for connected) |
| `POST /api/attendees/{id}/connections` `{"addressee_id", "message"}` | send a request |
| `POST /api/attendees/{id}/connections/{cid}/accept` or `/decline` | respond (addressee only) |
| `DELETE /api/attendees/{id}/connections/{cid}` | withdraw a request or remove a connection |

## Feature 4: Dynamic Event Experience Personalization (done)

The attendee's home page (`/dashboard`, where attendees land after logging in). It **combines the other features' outputs** instead of re-implementing them, then orders them with a rule-based policy (`services/personalization.py`):

`priority = 100 × (0.50 × urgency + 0.35 × relevance + 0.15 × state)`

| Factor | Meaning |
|---|---|
| urgency | How soon it needs attention. A registered session decays with a 12 h half-life, so one starting now scores 1 and one 12 h away scores 0.5. Notices use a 48 h half-life. |
| relevance | How personal it is. Your own registrations score 1, a recommendation scores its Feature 1 match, a person scores their Feature 3 match. |
| state | What your situation calls for. A new user needs set-up, someone with few plans needs suggestions, a session starting soon needs a reminder. |

Each section shows its priority, its three factors and plain-language reasons ("Why here?"). The priority is computed with exact decimal arithmetic, so it can be recomputed from the displayed factors.

| Section | Built from |
|---|---|
| Up next | Your registered sessions that haven't ended, with countdowns, 24 h reminders and clashes between your own registrations |
| Needs your attention | Overlapping registrations; saved sessions that overlap (Feature 2); saved sessions that were cancelled; saved sessions running out of seats or starting within 48 h; pending connection requests |
| Event notices | Organizer announcements for your events, plus unread changes to your sessions. Notices about finished sessions or events are dropped. |
| Your events | Each event you attend, with your sessions. A ticket and entry window appear only when one was actually issued. |
| Recommended for you | Feature 1 recommendations (same scores as Discover), flagged "related to" or "same time as" your registrations |
| People you could meet | Feature 3 matches you aren't already connected with, and pending requests |
| Get started / Popular | Fallbacks for new attendees: a set-up checklist, and popular plus featured sessions |

**Notification preferences** (`GET/PUT /api/attendees/{id}/notification-preferences`) cover reminders, announcements, networking and recommendations. Switching one off stops those notifications being created and hides that dashboard section. Changes to sessions or events you registered for are always delivered.

**Announcements:** organizers post them from the event page (`POST /api/organizer/events/{id}/announcements`). Only a published event that hasn't ended can have one. People already registered get a notification. Everyone attending the event, including people who register later, sees it on their dashboard and on the event page (`GET /api/events/{id}/announcements`).

| Endpoint | Purpose |
|---|---|
| `GET /api/attendees/{id}/dashboard` | Ordered sections with reasons, plus summary counts |
| `GET/PUT /api/attendees/{id}/notification-preferences` | Read or change preferences (partial updates) |
| `GET/POST /api/organizer/events/{id}/announcements`, `DELETE .../{announcement_id}` | Organizer announcements |
| `GET /api/events/{id}/announcements` | Public announcements for a listed event |

Tests: `tests/test_feature4.py` has 26 real-life scenarios, for example a session starting in an hour, one already over, a clash caused by an organizer's move, students with different interests, muted announcements, and tickets. `audit_counts.py` independently recomputes every attendee's dashboard.

## Event lifecycle: draft → admin approval → published

1. **Create a draft.** The new-event form compares the chosen dates with every booked event on EventPass (approved or awaiting approval) and warns about overlaps. A clash at the same venue is highlighted. My Events also shows a **Booked dates on EventPass** calendar.
2. **Prepare the event.** Add rooms, sessions and gate staff.
   - **Room availability** shows each room's booked and free slots for the chosen day.
   - In the session form, the selected room's free slots are clickable and fill in the start and end time.
   - Room and speaker double-booking is refused.
3. **Submit for approval.** This is only possible when the checklist is complete: at least one room, at least one session, a room for every session, and at least one gate staff member. Every admin is notified.
4. **The admin decides.** Approve (optional note) or Reject (reason required), and the organizer is notified either way. The organizer can fix a rejected event and resubmit it.
5. **Attendees see it.** Only approved (published) events appear, under **Discover → Browse events**. Each event page lists all of its sessions.

**Admin → All events** lists every event, grouped as Running now, Upcoming (booked), Awaiting approval, Rejected, Cancelled, Past, Removed and Drafts. Each event shows its session, attendee and registration counts. The admin can:
- **Attendees:** see everyone registered, with name, email, phone, verification status and their sessions, and download a CSV.
- **Cancel event** (reason required): calls off an approved or pending event. The organizer and registered attendees are notified, it leaves everyone's timetable, and the organizer can no longer edit it.
- **Revoke approval** (reason required): hides the event again as rejected. The organizer is notified and can fix and resubmit it.
- **Remove listing** and **Restore**.

**Admin → All sessions** lists every session on the platform (the cards attendees see), with its event, date and time, room, speakers and registrations. It has search and an event filter.
- **Attendees** for each session.
- **Cancel session** and **Reinstate**, with the same rules and notifications as the organizer.
- **Sessions (n)** on each event in All events expands to show that event's sessions.
- The overview cards show the total **Events** and **Sessions**.

| Endpoint | |
|---|---|
| `POST /api/organizer/events` | create a draft |
| `GET /api/organizer/calendar` | booked events on the platform, plus your own |
| `GET /api/organizer/events/{id}/availability?date=YYYY-MM-DD` | each room's booked and free slots for that day |
| `POST /api/organizer/events/{id}/submit` | submit (422 lists what is missing) |
| `GET /api/admin/events?phase=running\|upcoming\|past\|…` | all events with counts |
| `POST /api/admin/events/{id}/approve` or `/reject` | decide on a submission |
| `POST /api/admin/events/{id}/cancel` or `/revoke` `{"reason"}` | act on an approved event |
| `GET /api/admin/events/{id}/attendees` | registrants with details and sessions |
| `GET /api/admin/sessions?event_id=&q=` | every session across all events |
| `GET /api/admin/sessions/{id}/attendees` | registrants of one session |

## Real-world rules and notifications

**Organizer rules**, all enforced by the API:
- A room can't host two sessions at once, and a speaker can't be in two sessions at once.
- Capacity can't go below the current number of registrations, or above the room's size.
- Sessions must fall within the event dates. Event dates can't be changed so that sessions fall outside.
- New events can't start in the past.
- Publishing needs at least one session that isn't cancelled.

**Time zones:** every event has a time zone. All date and time fields and labels use it, not the viewer's browser zone.

**Cancelling:** "Cancel session" asks for confirmation and says how many attendees will be notified. **Reinstate** undoes it, as long as the room and speakers are still free. Moving a session marks it "moved".

**Notifications** (the bell) are created only by real actions:

| Action | Who is notified |
|---|---|
| Session moved, cancelled or reinstated | Attendees who registered for or saved it |
| Event unpublished or removed | Its attendees, plus the organizer when an admin removes it |
| Organizer approved or rejected | The organizer |
| Event submitted for approval | All administrators |
| Event approved (with note) or rejected (with reason) | The event's organizer |
| Event cancelled by an admin (with reason) | The organizer and registered attendees |
| Approval revoked (with reason) | The organizer, plus attendees ("withdrawn by an administrator") |
| Connection requested or accepted | The other attendee |

**Empty responses:** remove and cancel actions return a true empty `204`.

## Feature status

| # | Feature | Status | Where |
|---|---|---|---|
| 1 | Interest-Based Recommender | done | `feature1_recommender.py`, `pages/attendee/Discover.jsx` |
| 2 | Conflict-Free Schedule Builder | **done** | `feature2_schedule.py`, `services/scheduler.py`, `pages/attendee/MySchedule.jsx` |
| 3 | Networking Matcher | **done** | `feature3_networking.py`, `services/networking.py`, `pages/attendee/Networking.jsx` |
| 4 | Dynamic Experience Personalization | **done** | `feature4_dashboard.py`, `services/personalization.py`, `pages/attendee/Dashboard.jsx` |
| 5 | Occupancy & Congestion Risk | tables ready | `module2_crowd.py` |
| 6 | Entry Slot Allocator | tables ready | `entry_slot_*` |
| 7 | Venue Route Optimizer | venue graph seeded | `venue_nodes`, `venue_edges` |
| 8 | Capacity Violation Detector | tables ready, staff guard ready | `check_ins`, `staff.py` |
| 9–12 | Forecasting, Disruption, Resources, Performance | tables ready, events emitted | `module3_intelligence.py` |
| Tickets | SSLCommerz checkout and QR tickets | client and tables ready | `services/integrations/sslcommerz.py` |

## Project layout

```
backend/app/
  core/       config, security (bcrypt + JWT with purpose), permissions, events (domain event bus)
  db/         engine/session, Base
  models/     all tables, grouped by module
  services/   sessions, recommender, audit, email, integrations/ (sslcommerz, gemini, google_maps)
  api/deps.py get_current_user, require_permission, attendee_in_path
  api/routes/ auth, admin, organizer, staff, catalog, feature1_recommender, feature2_schedule, module2/3 stubs
frontend/src/
  api/        client.js (fetch + JWT), endpoints.js (one function per endpoint)
  auth/       AuthContext (user, permissions, can())
  components/ TopNav, Layout, EventCard, InterestChip, ui (Button, Modal, Dropdown, toasts), icons, feature1/
  hooks/      useSessionActions (register / add to schedule)
  pages/      attendee/, organizer/, admin/, staff/, auth pages
  assets/icons/  SVGs exported from Figma
```

## Everyday commands (run from `backend/`)

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --port 1269        # API only
alembic revision --autogenerate -m "add x"       # after changing a model
alembic upgrade head                             # apply migrations
python seed.py                                   # reset demo data (wipes the dev DB)
pytest                                           # 83 tests
ruff check .                                     # lint
```

## External API keys and deployment

- Put keys in `backend/.env`. Every integration is optional, and `/api/health` shows which keys are set.
- Email is written to the API log until a mail provider is set up, and the verification link is also returned in development.
- `render.yaml` deploys the API and database to Render. The `frontend/` folder deploys to Vercel with `VITE_API_URL` set to the Render URL.
