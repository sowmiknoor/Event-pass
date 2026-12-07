"""Module 1 - Intelligent Event Experience Engine (Features 1-4)."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import ConnectionStatus


# ---------- Feature 1: Interest-Based Recommender ----------
class Interest(Base):
    __tablename__ = "interests"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    group_name: Mapped[str] = mapped_column(String(60), index=True)  # Technology, Science & Health ...


class AttendeeInterest(Base):
    __tablename__ = "attendee_interests"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    interest_id: Mapped[int] = mapped_column(ForeignKey("interests.id", ondelete="CASCADE"), primary_key=True)


class SessionTag(Base):
    __tablename__ = "session_tags"

    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    interest_id: Mapped[int] = mapped_column(ForeignKey("interests.id", ondelete="CASCADE"), primary_key=True)


class Interaction(TimestampMixin, Base):
    """A view or save of a session (implicit preference signal)."""
    __tablename__ = "interactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))    # view | save


# ---------- Feature 2: Conflict-Free Schedule Builder ----------
class ScheduleItem(TimestampMixin, Base):
    """A session the attendee wants; `in_timetable` marks the ones the weighted
    interval scheduling result kept."""
    __tablename__ = "schedule_items"
    __table_args__ = (UniqueConstraint("attendee_id", "session_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    attendee_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    preference_score: Mapped[float] = mapped_column(Float, default=0)
    in_timetable: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(20), default="manual")   # manual | optimizer | recovery
    # The attendee's own override of the Feature 1 weight: must (always kept, like a
    # registration) | high (x2) | normal (x1) | low (x0.5). See feature2_schedule.PRIORITY.
    priority: Mapped[str] = mapped_column(String(10), default="normal", server_default="normal")


# ---------- Feature 3: Networking Matcher ----------
class NetworkingProfile(TimestampMixin, Base):
    __tablename__ = "networking_profiles"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    opted_in: Mapped[bool] = mapped_column(Boolean, default=False)
    headline: Mapped[str | None] = mapped_column(String(150))
    bio: Mapped[str | None] = mapped_column(Text)
    skills: Mapped[list | None] = mapped_column(JSON)       # ["python", "ui design"]
    goals: Mapped[list | None] = mapped_column(JSON)        # ["find a mentor", "hire interns"]
    linkedin_url: Mapped[str | None] = mapped_column(String(255))


class Connection(TimestampMixin, Base):
    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("requester_id", "addressee_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    addressee_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(10), default=ConnectionStatus.PENDING)
    message: Mapped[str | None] = mapped_column(String(300))
    match_score: Mapped[float | None] = mapped_column(Float)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
