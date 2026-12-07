"""Import every model so `Base.metadata` is complete (needed by Alembic)."""

from app.db.base import Base
from app.models.crowd import (
    AttendanceHistory,
    CheckIn,
    EntrySlot,
    EntrySlotAssignment,
    EntrySlotConfig,
    OccupancyForecast,
)
from app.models.events import (
    Event,
    FavoriteSpeaker,
    Room,
    Session,
    SessionSpeaker,
    Speaker,
    Venue,
    VenueEdge,
    VenueNode,
)
from app.models.experience import (
    AttendeeInterest,
    Connection,
    Interaction,
    Interest,
    NetworkingProfile,
    ScheduleItem,
    SessionTag,
)
from app.models.intelligence import (
    AttendanceForecast,
    Disruption,
    PerformanceInsight,
    RecoverySuggestion,
    RoomAllocation,
    StaffAllocation,
)
from app.models.notifications import Announcement, Notification
from app.models.tickets import Booking, Payment, SessionRegistration, Ticket, TicketCategory
from app.models.users import AuditLog, OrganizerProfile, Permission, StaffAssignment, User

__all__ = [
    "Base",
    # users / admin
    "User",
    "OrganizerProfile",
    "StaffAssignment",
    "Permission",
    "AuditLog",
    # events / venue
    "Venue",
    "Event",
    "Room",
    "Speaker",
    "Session",
    "SessionSpeaker",
    "FavoriteSpeaker",
    "VenueNode",
    "VenueEdge",
    # tickets
    "TicketCategory",
    "Booking",
    "Payment",
    "Ticket",
    "SessionRegistration",
    # module 1
    "Interest",
    "AttendeeInterest",
    "SessionTag",
    "Interaction",
    "ScheduleItem",
    "NetworkingProfile",
    "Connection",
    # module 2
    "AttendanceHistory",
    "OccupancyForecast",
    "EntrySlotConfig",
    "EntrySlot",
    "EntrySlotAssignment",
    "CheckIn",
    # module 3
    "AttendanceForecast",
    "Disruption",
    "RecoverySuggestion",
    "RoomAllocation",
    "StaffAllocation",
    "PerformanceInsight",
    # notifications
    "Notification",
    "Announcement",
]
