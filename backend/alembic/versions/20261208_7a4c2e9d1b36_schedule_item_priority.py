"""schedule item priority (Feature 2: attendee overrides the optimizer weight)

Revision ID: 7a4c2e9d1b36
Revises: 5e2b9c71a4d0
Create Date: 2026-12-08 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '7a4c2e9d1b36'
down_revision: str | None = '5e2b9c71a4d0'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('schedule_items', sa.Column('priority', sa.String(length=10), server_default='normal',
                                              nullable=False))


def downgrade() -> None:
    op.drop_column('schedule_items', 'priority')
