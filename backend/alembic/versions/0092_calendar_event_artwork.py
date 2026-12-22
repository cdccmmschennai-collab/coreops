"""0092 calendar event artwork

Holiday Image & GIF - Phase 1 (backend and storage).

    calendar_event_artwork      at most one optional picture per calendar event

The bytes live in their OWN table, not on company_calendar_events, so reading
the calendar never touches them. event_id is both the primary key and the
foreign key: one picture per event is a rule of the schema, replacing one
overwrites its row, and ON DELETE CASCADE removes it with the event.

BACKFILL: none. Every existing event simply has no artwork.

Revision ID: 0092_calendar_event_artwork
Revises: 0091_rework_approval_requests
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0092_calendar_event_artwork"
down_revision: Union[str, None] = "0091_rework_approval_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "calendar_event_artwork",
        sa.Column(
            "event_id", UUID,
            sa.ForeignKey("company_calendar_events.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("content_type", sa.String(20), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("is_animated", sa.Boolean(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("uploaded_by", UUID, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "content_type IN ('image/png', 'image/jpeg', 'image/webp', 'image/gif')",
            name="calendar_event_artwork_content_type_valid",
        ),
        sa.CheckConstraint(
            "byte_size > 0 AND byte_size = octet_length(content)",
            name="calendar_event_artwork_byte_size_valid",
        ),
    )


def downgrade() -> None:
    op.drop_table("calendar_event_artwork")
