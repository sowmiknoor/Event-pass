## What this changes
<!-- Feature number(s) and a short description -->

## Checklist
- [ ] Rebased on the latest `main` (`git pull --rebase origin main`)
- [ ] Only touched my own module's files, or explained below why a shared file changed
- [ ] New model change → one Alembic migration created **after** rebasing (single head)
- [ ] New permission key → added to my module's block in `permissions.py` + migration inserting its defaults
- [ ] Tests added/updated; `ruff check .` and `pytest` pass locally
- [ ] `npm run build` passes
- [ ] No `.env`, database dumps or personal data committed

## Shared files touched (if any)
<!-- e.g. app/models/__init__.py, permissions.py, README.md -->
