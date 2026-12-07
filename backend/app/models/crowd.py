"""Module 2 - Smart Crowd & Venue Navigation (Features 5, 6, 8).
Feature 7's venue graph lives in events.py (VenueNode / VenueEdge)."""
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import CheckInKind, CheckInResult


# ---------- Feature 5: Occupancy & Congestion Risk ----------
class AttendanceHistory(Base):
    """Past sessions: registrations vs. actual attendance (also feeds Feature 9)."""
    __tablename__ = "attendance_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_type: Mapped[str] = mapped_column(String(30), index=True)
    category: Mapped[str | None] = mapped_column(String(60))
    start_hour: Mapped[int | None] = mapped_column(Integer)
    weekday: Mapped[int | None] = mapped_column(Integer)
    registered: Mapped[int] = mapped_column(Integer)
    capacity: Mapped[int] = mapped_column(Integer)
    attended: Mapped[int] = mapped_column(Integer)
    source_session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id", ondelete="SET NULL"))


class OccupancyForecast(TimestampMixin, Base):
    """Stored result of one occupancy-risk calculation for a session."""
    __tablename__ = "occupancy_forecasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    registered: Mapped[int] = mapped_column(Integer)
    capacity: Mapped[int] = mapped_column(Integer)
    attendance_rate: Mapped[float] = mapped_column(Float)
    expected_attendance: Mapped[int] = mapped_column(Integer)
    utilization: Mapped[float] = mapped_column(Float)        # percent, e.g. 87.5
    risk_level: Mapped[str] = mapped_column(String(10))      # Low | Medium | High
    method: Mapped[str] = mapped_column(String(20))          # Baseline | ML model


# ---------- Feature 6: Queue-Aware Entry Slots ----------
class EntrySlotConfig(TimestampMixin, Base):
    __tablename__ = "entry_slot_configs"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    entrance_node_id: Mapped[int | None] = mapped_column(ForeignKey("venue_nodes.id", ondelete="SET NULL"))
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    slot_minutes: Mapped[int] = mapped_column(Integer)
    capacity_per_slot: Mapped[int] = mapped_column(Integer)


class EntrySlot(Base):
    __tablename__ = "entry_slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    config_id: Mapped[int] = mapped_column(ForeignKey("entry_slot_configs.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int] = mapped_column(Integer)
    assigned_count: Mapped[int] = mapped_column(Integer, default=0)


class EntrySlotAssignment(TimestampMixin, Base):
    __tablename__ = "entry_slot_assignments"
    __table_args__ = (UniqueConstraint("event_id", "attendee_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    slot_id: Mapped[int] = mapped_column(ForeignKey("entry_slots.id", ondelete="CASCADE"), index=True)
    attendee_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    changed_by_request: Mapped[bool] = mapped_column(default=False)


# ---------- Feature 8: Capacity Violation Detector ----------
class CheckIn(TimestampMixin, Base):
    """One scan by gate staff. session_id null = event gate entry."""
    __tablename__ = "check_ins"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id", ondelete="SET NULL"))
    attendee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(10), default=CheckInKind.ENTRY)
    result: Mapped[str] = mapped_column(String(10), default=CheckInResult.ACCEPTED)
    occupancy_after: Mapped[int | None] = mapped_column(Integer)
