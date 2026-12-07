"""In-process domain events: the connection point between features.

A feature *emits* an event after it commits; other features *subscribe*
without the emitter knowing about them. Examples of upcoming wiring:

    Feature 2 (schedule)       on SESSION_CANCELLED / SESSION_UPDATED -> re-check conflicts
    Feature 3 (networking)     on INTERESTS_UPDATED                   -> refresh match vectors
    Feature 5 (occupancy)      on REGISTRATION_CREATED/CANCELLED      -> recalculate risk
    Feature 10 (disruption)    on SESSION_CANCELLED / SESSION_UPDATED -> rank alternatives

Usage:
    from app.core.events import DomainEvent, emit, subscribe

    @subscribe(DomainEvent.SESSION_CANCELLED)
    def plan_recovery(session_id: int, **_): ...

    emit(DomainEvent.SESSION_CANCELLED, session_id=7, actor_id=3)

Handlers run synchronously after the emitting request committed; a failing
handler is logged and never breaks the request. Keep handlers small, or move
heavy work to a background task / job queue later without changing emitters.
"""
import logging
from collections import defaultdict
from collections.abc import Callable
from enum import StrEnum

log = logging.getLogger("eventpass.events")


class DomainEvent(StrEnum):
    USER_REGISTERED = "user.registered"
    ORGANIZER_REVIEWED = "organizer.reviewed"
    EVENT_SUBMITTED = "event.submitted"          # organizer -> waiting for admin approval
    EVENT_REVIEWED = "event.reviewed"            # payload: approved=bool, note
    EVENT_PUBLISHED = "event.published"
    EVENT_UNPUBLISHED = "event.unpublished"
    EVENT_REMOVED = "event.removed"
    EVENT_CANCELLED = "event.cancelled"          # by an administrator; payload: reason
    EVENT_ANNOUNCED = "event.announced"          # organizer posted an announcement; payload: announcement_id
    SESSION_CREATED = "session.created"
    SESSION_UPDATED = "session.updated"          # payload: changed=[...fields]
    SESSION_CANCELLED = "session.cancelled"
    REGISTRATION_CREATED = "registration.created"
    REGISTRATION_CANCELLED = "registration.cancelled"
    INTERESTS_UPDATED = "interests.updated"
    INTERACTION_RECORDED = "interaction.recorded"
    SCHEDULE_ITEM_ADDED = "schedule.item_added"
    SCHEDULE_ITEM_REMOVED = "schedule.item_removed"
    SCHEDULE_OPTIMIZED = "schedule.optimized"
    NETWORKING_PROFILE_UPDATED = "networking.profile_updated"
    CONNECTION_REQUESTED = "connection.requested"
    CONNECTION_RESPONDED = "connection.responded"        # payload: status=accepted|declined


Handler = Callable[..., None]
_handlers: dict[str, list[Handler]] = defaultdict(list)


def subscribe(event: DomainEvent) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        _handlers[event].append(fn)
        return fn
    return register


def emit(event: DomainEvent, **payload) -> None:
    log.info("domain event %s %s", event, payload)
    for handler in list(_handlers.get(event, [])):
        try:
            handler(**payload)
        except Exception:  # noqa: BLE001 - one bad subscriber must not break the request
            log.exception("handler %s failed for %s", getattr(handler, "__name__", handler), event)


def unsubscribe(event: DomainEvent, fn: Handler) -> None:
    if fn in _handlers.get(event, []):
        _handlers[event].remove(fn)


def clear_subscribers() -> None:
    """For tests."""
    _handlers.clear()
