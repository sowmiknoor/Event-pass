"""Reset the development database to a clean starting state.

    python seed.py          admin + interest catalog + demo accounts (attendees, organizers, gate staff)
    python seed.py --bare   only the admin account and the interest catalog

Only *accounts and the interest catalog* are created. There are NO events,
sessions, registrations, views/saves or approvals: every event an attendee sees
must be created by an organizer in the app and approved by an administrator in
the Admin Console, so it has a real organizer and admin record in the audit log.
The demo organizers start as "pending" for the same reason: log in as the admin
and approve them first.

WARNING: empties every table first. Refuses to run when ENVIRONMENT=production.
Password for every seeded account: password123
"""
import sys

from sqlalchemy import text

from app.core.config import settings
from app.core.permissions import sync_default_permissions
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import AuditLog, Base, Interest, OrganizerProfile, User
from app.models.enums import ApprovalStatus, Role

# Same groups and order as the "Select Your Interests" modal.
INTERESTS = {
    "Technology": ["Artificial Intelligence", "Machine Learning", "Robotics", "Data Science", "Cybersecurity",
                   "Cloud & DevOps", "Web Development", "IoT"],
    "Science & Health": ["Neuroscience", "Medical Imaging", "Bioinformatics", "Healthcare"],
    "Career & Community": ["Research", "Entrepreneurship", "Hackathons", "UI/UX Design", "Careers"],
}


def reset(db) -> None:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def seed_accounts(db, pw: str, bare: bool) -> dict[str, User]:
    """Admin always; demo accounts keep ids 1-6 in the order the Postman collection
    uses (1 Rahim, 2 Nadia attendees, 3 Ayesha organizer). Attendees start empty:
    no interests, registrations or activity. The gate staff account has no event until an
    organizer assigns it to one."""
    accounts = [("Admin User", "admin", Role.ADMIN)] if bare else [
        ("Rahim Noor", "rahim", Role.ATTENDEE), ("Nadia Ahmed", "nadia", Role.ATTENDEE),
        ("Ayesha Khan", "ayesha", Role.ORGANIZER), ("Karim Uddin", "staff", Role.GATE_STAFF),
        ("Admin User", "admin", Role.ADMIN), ("Tanvir Hasan", "tanvir", Role.ORGANIZER)]
    users = {}
    for name, key, role in accounts:          # one by one so ids follow this order
        users[key] = User(name=name, email=f"{key}@eventpass.dev", role=role, password_hash=pw, email_verified=True)
        db.add(users[key])
        db.flush()
    db.add_all(Interest(name=n, group_name=g) for g, names in INTERESTS.items() for n in names)
    db.flush()
    return users


def seed_organizer_applications(db, users: dict[str, User]) -> None:
    """Both demo organizers have applied and wait for an administrator, exactly as if they
    had signed up in the app. Approving them in the Admin Console records who approved them."""
    db.add_all([
        OrganizerProfile(user_id=users["ayesha"].id, organization_name="BRACU Computer Club",
                         contact_email="club@eventpass.dev", status=ApprovalStatus.PENDING),
        OrganizerProfile(user_id=users["tanvir"].id, organization_name="BRACU Robotics Society",
                         contact_email="robotics@eventpass.dev",
                         description="Student society running robotics workshops and competitions.",
                         status=ApprovalStatus.PENDING),
    ])


def main() -> None:
    if settings.is_production:
        sys.exit("Refusing to seed a production database.")
    bare = "--bare" in sys.argv
    db = SessionLocal()
    try:
        reset(db)
        sync_default_permissions(db, only_missing_keys=False)
        pw = hash_password("password123")
        users = seed_accounts(db, pw, bare)
        if not bare:
            seed_organizer_applications(db, users)
        db.add(AuditLog(actor_id=None, action="system.setup", entity_type=None, entity_id=None,
                        details={"mode": "bare" if bare else "demo accounts"}))
        db.commit()

        db_name = settings.database_url.rsplit("/", 1)[-1]
        if bare:
            print(f"Set up {db_name}: admin@eventpass.dev + {sum(map(len, INTERESTS.values()))} interests.")
        else:
            print(f"Set up {db_name}: demo accounts + {sum(map(len, INTERESTS.values()))} interests, no events.")
            print("Logins (password123): admin@ ayesha@ tanvir@ (organizers, pending approval) staff@ rahim@ nadia@"
                  " -> @eventpass.dev")
            print("Next: approve an organizer as admin, create + submit an event as that organizer, approve it.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
