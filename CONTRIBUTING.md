# Contributing to EventPass

Three developers build EventPass in parallel, one workstream each (CSE471 project plan):

| Workstream | Features | Owner |
|---|---|---|
| Module 1: Intelligent Event Experience Engine | 1 Recommender, 2 Schedule builder, 3 Networking, 4 Personalized dashboard | Member 1 (done) |
| Module 2: Smart Crowd & Venue Navigation | 5 Occupancy risk, 6 Entry slots, 7 Venue routing, 8 Capacity detector | Member 2 |
| Module 3: Event Intelligence & Organizer Decision Support | 9 Forecasting, 10 Disruption recovery, 11 Resource allocation, 12 Performance | Member 3 |
| Shared foundation | Auth, events and sessions, registration, tickets, admin, notifications | Everyone, through small reviewed PRs |

The project is laid out so that **each workstream works in its own files**. If you only touch the files in your row below, your branch will merge without conflicts.

## 1. Branches and pull requests

- `main` is always working and deployable. Nobody pushes to it directly; every change goes through a pull request (PR) that passes CI.
- Make one branch per feature, starting from an up-to-date `main`:
  ```bash
  git checkout main && git pull
  git checkout -b feature/f5-occupancy-risk        # or fix/..., docs/...
  ```
- Keep branches short-lived and PRs small, one feature or fix each. Large, long-running branches are what cause conflicts.
- Bring in other people's merged work **at least once a day**, by rebasing rather than merging:
  ```bash
  git fetch origin && git rebase origin/main       # resolve anything small right away
  git push --force-with-lease                      # only ever on your own feature branch
  ```
- Merge PRs with **Squash and merge**, so each feature is one commit on `main`.

## 2. Where your code goes

| Part | Module 2 (Features 5–8) | Module 3 (Features 9–12) |
|---|---|---|
| API routes | `backend/app/api/routes/module2_crowd.py` (or `feature5_*.py` etc.) | `backend/app/api/routes/module3_intelligence.py` (or `feature9_*.py` etc.) |
| Logic and algorithms | `backend/app/services/<your_feature>.py` | `backend/app/services/<your_feature>.py` |
| Database models | `backend/app/models/crowd.py` (already has check-ins, entry slots, occupancy) | `backend/app/models/intelligence.py` (already has forecasts, disruptions, allocations) |
| Tests | `backend/tests/test_feature5.py` … | `backend/tests/test_feature9.py` … |
| Frontend pages | `frontend/src/pages/module2/` | `frontend/src/pages/module3/` |
| Frontend routes and menu | `frontend/src/routes/module2.routes.jsx` | `frontend/src/routes/module3.routes.jsx` |
| Frontend API calls | `frontend/src/api/module2.js` (import `api` from `./client.js`) | `frontend/src/api/module3.js` |

You never need to edit these, because new files are picked up automatically:
- **`backend/app/main.py`**: every module in `app/api/routes/` that defines `router = APIRouter(...)` is mounted.
- **`frontend/src/App.jsx` and `TopNav.jsx`**: every `src/routes/*.routes.jsx` file is loaded, and entries with a `nav` appear in the top menu. Module 2 uses nav order 50–79.

## 3. Shared files: the rules

| File | Rule |
|---|---|
| `backend/app/core/permissions.py` | Add keys **only in your module's block** (`_MODULE2` / `_MODULE3` and their `_DEFAULTS`). Every new key also needs a migration that inserts its default rows (see `alembic/versions/*_feature4_personalization.py`). |
| `backend/app/models/__init__.py` | Add your new model classes to **your module file's import block** and to `__all__`. |
| `backend/app/core/events.py` | Add new event names at the end of the enum. To react to another feature, **subscribe** to its events instead of editing its code. |
| `backend/app/services/sessions.py` | Shared session queries, `session_card()` and the attendee listing rule. Reuse them; ask in a PR before changing them. |
| `README.md` | Edit only your feature's own section and its row in the status table. |

Reuse what exists instead of duplicating it:
- registration counts: `services/sessions.event_registration_stats()` and `registered_counts()`
- match scores: `services/recommender.score_sessions()`
- the schedule optimizer: `services/scheduler.py`
- notifications: `services/notifications.notify(...)`, which respects users' preferences

## 4. Database migrations

Two branches that each add a migration end up with **two Alembic heads** once both are merged. CI refuses that. To avoid it:

1. Create your migration **after** rebasing on the latest `main`:
   ```bash
   git fetch origin && git rebase origin/main
   alembic upgrade head
   alembic revision --autogenerate -m "feature 5 occupancy forecasts"
   ```
2. One migration per PR. Review the generated file, because autogenerate is not always right.
3. If CI says "more than one head" after someone else's merge, rebase and then either change your migration's `down_revision` to the new head, or run:
   ```bash
   alembic merge heads -m "merge feature 5 and feature 9 migrations"
   ```
4. CI also runs `alembic check`. If you changed a model without writing a migration, the PR fails.

## 5. Before you open a PR

```bash
cd backend  && ruff check . && pytest -q          # includes the independent recount (audit)
cd frontend && npm run build
```

- Every number shown to users must be calculated from real data. `python audit_counts.py` recomputes the existing ones independently; add checks for yours.
- Never commit `.env` files, database dumps (`backup_*.sql`) or personal data. The `.gitignore` already excludes them.
- Commit messages: imperative and specific, for example `Add occupancy risk bands for sessions (F5)`.

## 6. Local setup

See the README's **Quick start**: `./scripts/setup.sh`, then `./scripts/dev.sh`. For realistic data, run `python seed.py` and then `python populate.py` in `backend/`.
