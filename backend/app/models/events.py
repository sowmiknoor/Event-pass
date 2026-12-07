"""Events, venues, rooms, sessions, speakers and the indoor venue graph."""
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import CapacityPolicy, EventStatus, SessionStatus, VenueNodeKind

if TYPE_CHECKING:
    from app.models.users import User


class Venue(TimestampMixin, Base):
    """Physical location; lat/lng are shown with the Google Maps Platform API."""
    __tablename__ = "venues"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    address: Mapped[str | None] = mapped_column(String(255))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    google_place_id: Mapped[str | None] = mapped_column(String(255))


class Event(TimestampMixin, Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"))
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(60))   # festival, conference, workshop ...
    banner_url: Mapped[str | None] = mapped_column(String(500))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default=EventStatus.DRAFT, index=True)
    # IANA zone used to show "Day 1, 10:00 AM" in the venue's local time
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Dhaka", server_default="Asia/Dhaka")
    # Set by an administrator when a listing is removed (common workflow 2)
    moderation_note: Mapped[str | None] = mapped_column(Text)
    # The administrator approval that put the event in front of attendees. Set only by
    # the admin approve endpoint and cleared whenever the event leaves "published", so a
    # published row without it (e.g. inserted by a script) is never shown to attendees.
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Module 2 defaults an organizer can override per session
    default_capacity_policy: Mapped[str] = mapped_column(String(10), default=CapacityPolicy.WARN)

    venue: Mapped[Venue | None] = relationship()
    organizer: Mapped["User"] = relationship(foreign_keys=[organizer_id])
    sessions: Mapped[list["Session"]] = relationship(back_populates="event", cascade="all, delete-orphan")
    rooms: Mapped[list["Room"]] = relationship(back_populates="event", cascade="all, delete-orphan")


class Room(TimestampMixin, Base):
    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("event_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    capacity: Mapped[int] = mapped_column(Integer)
    equipment: Mapped[list | None] = mapped_column(JSON)        # ["projector", "mic", ...]
    venue_node_id: Mapped[int | None] = mapped_column(ForeignKey("venue_nodes.id", ondelete="SET NULL"))

    event: Mapped[Event] = relationship(back_populates="rooms")


class Speaker(TimestampMixin, Base):
    __tablename__ = "speakers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    organization: Mapped[str | None] = mapped_column(String(150))
    bio: Mapped[str | None] = mapped_column(Text)
    photo_url: Mapped[str | None] = mapped_column(String(500))


class Session(TimestampMixin, Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    session_type: Mapped[str] = mapped_column(String(30))       # Talk, Workshop, Competition, Showcase
    category: Mapped[str | None] = mapped_column(String(60))    # matches Interest.group_name
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default=SessionStatus.SCHEDULED)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False)
    equipment_needs: Mapped[list | None] = mapped_column(JSON)
    # Feature 8: occupancy counter guarded with SELECT ... FOR UPDATE on check-in
    capacity_policy: Mapped[str | None] = mapped_column(String(10))   # null -> event default
    checked_in_count: Mapped[int] = mapped_column(Integer, default=0)

    event: Mapped[Event] = relationship(back_populates="sessions")
    room: Mapped[Room | None] = relationship()
    speakers: Mapped[list[Speaker]] = relationship(secondary="session_speakers")
    tags: Mapped[list["Interest"]] = relationship(secondary="session_tags")  # noqa: F821


class SessionSpeaker(Base):
    __tablename__ = "session_speakers"

    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    speaker_id: Mapped[int] = mapped_column(ForeignKey("speakers.id", ondelete="CASCADE"), primary_key=True)


class FavoriteSpeaker(TimestampMixin, Base):
    __tablename__ = "favorite_speakers"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    speaker_id: Mapped[int] = mapped_column(ForeignKey("speakers.id", ondelete="CASCADE"), primary_key=True)


class VenueNode(Base):
    """Feature 7: a point on the manually configured indoor venue graph.
    x / y are positions on the virtual map (not real coordinates)."""
    __tablename__ = "venue_nodes"
    __table_args__ = (UniqueConstraint("event_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default=VenueNodeKind.CORRIDOR)
    floor: Mapped[int] = mapped_column(Integer, default=0)
    x: Mapped[float] = mapped_column(Float, default=0)
    y: Mapped[float] = mapped_column(Float, default=0)


class VenueEdge(Base):
    """Feature 7: a walkable connection with a distance / cost weight."""
    __tablename__ = "venue_edges"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    from_node_id: Mapped[int] = mapped_column(ForeignKey("venue_nodes.id", ondelete="CASCADE"))
    to_node_id: Mapped[int] = mapped_column(ForeignKey("venue_nodes.id", ondelete="CASCADE"))
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    bidirectional: Mapped[bool] = mapped_column(Boolean, default=True)
    accessible: Mapped[bool] = mapped_column(Boolean, default=True)   # wheelchair friendly
