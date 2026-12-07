"""The current user's notifications (the bell in the top bar)."""
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select, update

from app.api.deps import CurrentUser, DbSession
from app.models.notifications import Notification

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


def _out(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link,
            "created_at": n.created_at, "read": n.read_at is not None}


@router.get("")
def my_notifications(db: DbSession, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.id.desc()).limit(limit))
    unread = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)))
    return {"unread": unread, "items": [_out(n) for n in rows]}


@router.post("/{notification_id}/read")
def mark_read(notification_id: int, db: DbSession, user: CurrentUser):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    if not n.read_at:
        n.read_at = datetime.now(UTC)
        db.commit()
    return _out(n)


@router.post("/read-all")
def mark_all_read(db: DbSession, user: CurrentUser):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
               .values(read_at=datetime.now(UTC)))
    db.commit()
    return {"unread": 0}
