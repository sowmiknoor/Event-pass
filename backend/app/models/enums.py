"""String enums used across models. Stored as VARCHAR so adding a value never
needs a Postgres ALTER TYPE migration."""
from enum import StrEnum


class Role(StrEnum):
    ATTENDEE = "attendee"
    ORGANIZER = "organizer"
    GATE_STAFF = "gate_staff"
    ADMIN = "admin"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class EventStatus(StrEnum):
    DRAFT = "draft"                  # unpublished by the organizer
    PENDING_REVIEW = "pending_review"  # submitted, waiting for an administrator
    REJECTED = "rejected"            # administrator declined it (reason in moderation_note)
    PUBLISHED = "published"          # approved: visible to attendees
    CANCELLED = "cancelled"
    REMOVED = "removed"          # taken down by an administrator
    COMPLETED = "completed"


class SessionStatus(StrEnum):
    SCHEDULED = "scheduled"
    MOVED = "moved"
    CANCELLED = "cancelled"


class CapacityPolicy(StrEnum):
    WARN = "warn"                # allow check-in past capacity but warn staff
    BLOCK = "block"              # refuse check-in once capacity is reached


class BookingStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class PaymentStatus(StrEnum):
    INITIATED = "initiated"
    VALID = "valid"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TicketStatus(StrEnum):
    VALID = "valid"
    USED = "used"
    VOID = "void"


class VenueNodeKind(StrEnum):
    ENTRANCE = "entrance"
    ROOM = "room"
    CORRIDOR = "corridor"
    STAIRS = "stairs"
    ELEVATOR = "elevator"
    EXIT = "exit"
    FACILITY = "facility"        # washroom, help desk, food court ...


class CheckInKind(StrEnum):
    ENTRY = "entry"
    EXIT = "exit"


class CheckInResult(StrEnum):
    ACCEPTED = "accepted"
    WARNED = "warned"
    BLOCKED = "blocked"


class ConnectionStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"


class RiskLevel(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class DisruptionKind(StrEnum):
    CANCELLED = "cancelled"
    MOVED = "moved"


class SuggestionStatus(StrEnum):
    SUGGESTED = "suggested"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPLIED = "applied"
