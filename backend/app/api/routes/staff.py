"""Gate staff responsibilities. Today: see the events you are assigned to.
Ticket QR validation and Feature 8 room check-ins will be added under this
prefix (e.g. POST /api/staff/check-ins) and checked with `assigned_event`."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSessionT

from app.api.deps import DbSession, require_permission
from app.models import Event, Room, StaffAssignment, User

router = APIRouter(prefix="/api/staff", tags=["Gate Staff"])

Staff = Annotated[User, Depends(require_permission("checkin:record"))]


def assigned_event(db: DbSessionT, staff: User, event_id: int) -> Event:
    """The event if `staff` is assigned to it; use this in every check-in endpoint."""
    ok = db.scalar(select(StaffAssignment.id).where(StaffAssignment.user_id == staff.id,
                                                    StaffAssignment.event_id == event_id))
    if not ok:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not assigned to this event")
    return db.get(Event, event_id)


@router.get("/assignments")
def my_assignments(db: DbSession, staff: Staff):
    rows = db.execute(select(StaffAssignment, Event).join(Event, Event.id == StaffAssignment.event_id)
                      .where(StaffAssignment.user_id == staff.id).order_by(Event.starts_at)).all()
    out = []
    for a, e in rows:
        rooms = db.scalars(select(Room).where(Room.event_id == e.id).order_by(Room.name))
        out.append({"event_id": e.id, "title": e.title, "starts_at": e.starts_at, "ends_at": e.ends_at,
                    "timezone": e.timezone,
                    "status": e.status, "duty": a.duty, "venue": e.venue.name if e.venue else None,
                    "rooms": [{"id": r.id, "name": r.name, "capacity": r.capacity} for r in rooms]})
    return out
