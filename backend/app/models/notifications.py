"""In-app notifications (the bell) and organizer announcements. Notifications are created
only by real actions, through domain-event subscribers in app/services/notifications.py."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))          # e.g. session.cancelled, connection.requested
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(200))  # frontend route to open
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What the notice is about, so Feature 4 can drop notices that are no longer relevant
    # (the session or event is over). Nullable: some notices (connections) concern no event.
    event_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("events.id", ondelete="SET NULL"), index=True)
    session_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sessions.id", ondelete="SET NULL"))


class Announcement(TimestampMixin, Base):
    """A notice an organizer posts to everyone attending one of their (published) events.
    Shown on attendees' dashboards until the event ends, and sent to the bell of people
    already registered who have announcements switched on."""
    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(Text)
