"""Module 3 - Event Intelligence & Organizer Decision Support (Features 9-12).
Feature 12 (performance analytics) is computed from existing tables and stores
only generated insight snapshots."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import SuggestionStatus


# ---------- Feature 9: Attendance Forecasting ----------
class AttendanceForecast(TimestampMixin, Base):
    __tablename__ = "attendance_forecasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    predicted_attendance: Mapped[int] = mapped_column(Integer)
    lower_bound: Mapped[int | None] = mapped_column(Integer)
    upper_bound: Mapped[int | None] = mapped_column(Integer)
    # "random_forest" | "attendance_rate_estimate" | "simulated_training" - always shown to users
    method: Mapped[str] = mapped_column(String(30))
    model_version: Mapped[str | None] = mapped_column(String(30))
    features: Mapped[dict | None] = mapped_column(JSON)


# ---------- Feature 10: Disruption & Recovery ----------
class Disruption(TimestampMixin, Base):
    __tablename__ = "disruptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))                  # cancelled | moved
    reason: Mapped[str | None] = mapped_column(Text)
    new_starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    new_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    new_room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RecoverySuggestion(TimestampMixin, Base):
    """Ranked replacement session for an affected attendee; applied only after
    the organizer approves it."""
    __tablename__ = "recovery_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    disruption_id: Mapped[int] = mapped_column(ForeignKey("disruptions.id", ondelete="CASCADE"), index=True)
    attendee_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    alternative_session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    score: Mapped[float] = mapped_column(Float)
    rank: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default=SuggestionStatus.SUGGESTED)
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


# ---------- Feature 11: Resource Allocation ----------
class RoomAllocation(TimestampMixin, Base):
    __tablename__ = "room_allocations"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    score: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="proposed")   # proposed | accepted | rejected


class StaffAllocation(TimestampMixin, Base):
    __tablename__ = "staff_allocations"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default="proposed")


# ---------- Feature 12: Performance Intelligence ----------
class PerformanceInsight(TimestampMixin, Base):
    __tablename__ = "performance_insights"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    rule: Mapped[str] = mapped_column(String(60))          # e.g. "high_utilization"
    severity: Mapped[str] = mapped_column(String(10))      # info | warning | critical
    message: Mapped[str] = mapped_column(Text)
    metrics: Mapped[dict | None] = mapped_column(JSON)
