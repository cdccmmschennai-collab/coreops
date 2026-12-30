"""0093 employee submits_reports

Attendance-only employees: they use the tool for attendance and requests but
never file daily work reports.

    employees.submits_reports   NOT NULL, default true

BACKFILL: every existing employee is true, so nobody's behaviour changes until
a project manager turns the setting off.

Revision ID: 0093_employee_submits_reports
Revises: 0092_calendar_event_artwork
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0093_employee_submits_reports"
down_revision: Union[str, None] = "0092_calendar_event_artwork"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "employees",
        sa.Column(
            "submits_reports", sa.Boolean(),
            nullable=False, server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    op.drop_column("employees", "submits_reports")
