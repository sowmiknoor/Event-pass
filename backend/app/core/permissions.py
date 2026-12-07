"""Role-based permission catalog.

Every protected action checks a *permission*, not a role name, so an
administrator can change what each role may do (role_permissions table)
without code changes. New features add their keys here and to the defaults;
a migration then inserts the new defaults (see sync_default_permissions).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import Role
from app.models.users import Permission

# One block per workstream, so developers add their keys in their own block and parallel
# branches do not edit the same lines. A new key also needs a migration that inserts its
# default rows (see sync_default_permissions and alembic/versions/*_feature4_*.py).

# ---------- shared foundation: auth, events, registration, tickets, administration ----------
_FOUNDATION = {
    "sessions:register": "Register for sessions",
    "tickets:book": "Book and pay for tickets",
    "events:manage": "Create and edit own events, rooms and sessions",
    "events:publish": "Submit own events for approval, or unpublish them",
    "staff:manage": "Create gate staff accounts for own events",
    "admin:organizers": "Approve or reject organizer applications",
    "admin:users": "Activate, deactivate and change user roles",
    "admin:permissions": "Change role permissions",
    "admin:events": "Approve or reject events submitted by organizers",
    "admin:moderate": "Remove or restore event listings",
    "admin:audit": "View the audit log",
}
_FOUNDATION_DEFAULTS = {
    Role.ATTENDEE: ["sessions:register", "tickets:book"],
    Role.ORGANIZER: ["events:manage", "events:publish", "staff:manage"],
}

# ---------- Module 1: Intelligent Event Experience Engine (Features 1-4) ----------
_MODULE1 = {
    "interests:manage": "Select interests and record views/saves (Feature 1)",
    "recommendations:view": "See personalised session recommendations (Feature 1)",
    "schedule:manage": "Build a personal schedule (Feature 2)",
    "networking:use": "Opt in to attendee networking (Feature 3)",
    "dashboard:view": "See the personalised home dashboard and set notification preferences (Feature 4)",
}
_MODULE1_DEFAULTS = {
    Role.ATTENDEE: ["interests:manage", "recommendations:view", "schedule:manage", "networking:use",
                    "dashboard:view"],
}

# ---------- Module 2: Smart Crowd & Venue Navigation (Features 5-8) ----------
_MODULE2 = {
    "occupancy:view": "View occupancy and congestion risk (Feature 5)",
    "checkin:record": "Scan tickets and record room check-ins (Feature 8)",
}
_MODULE2_DEFAULTS = {
    Role.ORGANIZER: ["occupancy:view"],
    Role.GATE_STAFF: ["checkin:record"],
}

# ---------- Module 3: Event Intelligence & Organizer Decision Support (Features 9-12) ----------
_MODULE3 = {
    "analytics:view": "View forecasts and event analytics (Features 9-12)",
}
_MODULE3_DEFAULTS = {
    Role.ORGANIZER: ["analytics:view"],
}

_SECTIONS = [(_FOUNDATION, _FOUNDATION_DEFAULTS), (_MODULE1, _MODULE1_DEFAULTS),
             (_MODULE2, _MODULE2_DEFAULTS), (_MODULE3, _MODULE3_DEFAULTS)]

PERMISSIONS: dict[str, str] = {k: v for perms, _ in _SECTIONS for k, v in perms.items()}

DEFAULT_ROLE_PERMISSIONS: dict[str, list[str]] = {
    role: [p for _, defaults in _SECTIONS for p in defaults.get(role, [])]
    for role in (Role.ATTENDEE, Role.ORGANIZER, Role.GATE_STAFF)
}
# Administrators implicitly hold every permission (see effective_permissions).
DEFAULT_ROLE_PERMISSIONS[Role.ADMIN] = list(PERMISSIONS)


def effective_permissions(db: Session, role: str) -> set[str]:
    if role == Role.ADMIN:
        return set(PERMISSIONS)   # admins can never lock themselves out
    return set(db.scalars(select(Permission.permission).where(Permission.role == role)))


def sync_default_permissions(db: Session, *, only_missing_keys: bool = True) -> int:
    """Insert default (role, permission) rows. With only_missing_keys=True a
    permission key that already exists for *any* role is skipped, so an admin's
    earlier revocation is not undone. Returns the number of rows inserted."""
    existing = set(db.execute(select(Permission.role, Permission.permission)).all())
    known_keys = {p for _, p in existing}
    added = 0
    for role, perms in DEFAULT_ROLE_PERMISSIONS.items():
        if role == Role.ADMIN:
            continue
        for perm in perms:
            if (role, perm) in existing or (only_missing_keys and perm in known_keys):
                continue
            db.add(Permission(role=role, permission=perm))
            added += 1
    return added
