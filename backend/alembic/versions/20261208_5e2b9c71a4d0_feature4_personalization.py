"""feature 4: announcements, notification references and preferences, dashboard permission

Revision ID: 5e2b9c71a4d0
Revises: 3c81f0a2d4e7
Create Date: 2026-12-08 10:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '5e2b9c71a4d0'
down_revision: str | None = '3c81f0a2d4e7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'announcements',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('event_id', sa.Integer(), nullable=False),
        sa.Column('author_id', sa.Integer(), nullable=True),
        sa.Column('title', sa.String(length=150), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_announcements_event_id_events'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_announcements_author_id_users'),
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_announcements')),
    )
    op.create_index(op.f('ix_announcements_event_id'), 'announcements', ['event_id'])

    op.add_column('notifications', sa.Column('event_id', sa.Integer(), nullable=True))
    op.add_column('notifications', sa.Column('session_id', sa.Integer(), nullable=True))
    op.create_foreign_key(op.f('fk_notifications_event_id_events'), 'notifications', 'events',
                          ['event_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key(op.f('fk_notifications_session_id_sessions'), 'notifications', 'sessions',
                          ['session_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_notifications_event_id'), 'notifications', ['event_id'])

    op.add_column('users', sa.Column('notification_prefs', sa.JSON(), nullable=True))

    # New attendee permission (same rule as sync_default_permissions: skip if the key exists).
    op.execute("""
        INSERT INTO role_permissions (role, permission)
        SELECT 'attendee', 'dashboard:view'
        WHERE NOT EXISTS (SELECT 1 FROM role_permissions WHERE permission = 'dashboard:view')
    """)


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission = 'dashboard:view'")
    op.drop_column('users', 'notification_prefs')
    op.drop_index(op.f('ix_notifications_event_id'), table_name='notifications')
    op.drop_constraint(op.f('fk_notifications_session_id_sessions'), 'notifications', type_='foreignkey')
    op.drop_constraint(op.f('fk_notifications_event_id_events'), 'notifications', type_='foreignkey')
    op.drop_column('notifications', 'session_id')
    op.drop_column('notifications', 'event_id')
    op.drop_index(op.f('ix_announcements_event_id'), table_name='announcements')
    op.drop_table('announcements')
