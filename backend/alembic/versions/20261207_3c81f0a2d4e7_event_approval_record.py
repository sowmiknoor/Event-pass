"""event approval record (approved_by_id, approved_at)

Attendees only see events an administrator approved. Existing published events get
the record from their latest "event.approve" audit entry; published events with no
such entry (inserted by a script, or published by the old organizer-only flow) keep
NULL and stay hidden until an administrator approves them.

Revision ID: 3c81f0a2d4e7
Revises: 1dc235ef9bf4
Create Date: 2026-12-07 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '3c81f0a2d4e7'
down_revision: str | None = '1dc235ef9bf4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('events', sa.Column('approved_by_id', sa.Integer(), nullable=True))
    op.add_column('events', sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(op.f('fk_events_approved_by_id_users'), 'events', 'users',
                          ['approved_by_id'], ['id'], ondelete='SET NULL')
    op.execute("""
        UPDATE events e SET approved_by_id = a.actor_id, approved_at = a.created_at
        FROM (
            SELECT DISTINCT ON (entity_id) entity_id, actor_id, created_at
            FROM audit_logs
            WHERE action = 'event.approve' AND entity_type = 'event'
            ORDER BY entity_id, created_at DESC
        ) a
        WHERE e.id = a.entity_id AND e.status = 'published'
    """)


def downgrade() -> None:
    op.drop_constraint(op.f('fk_events_approved_by_id_users'), 'events', type_='foreignkey')
    op.drop_column('events', 'approved_at')
    op.drop_column('events', 'approved_by_id')
