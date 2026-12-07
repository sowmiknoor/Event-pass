"""Audit trail helper. Adds the row to the caller's transaction (no commit)."""
from sqlalchemy.orm import Session

from app.models import AuditLog


def record(db: Session, actor_id: int | None, action: str, entity_type: str | None = None,
           entity_id: int | None = None, **details) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, entity_type=entity_type, entity_id=entity_id,
                    details=details or None))
