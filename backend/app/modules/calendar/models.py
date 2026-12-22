"""Company Calendar Event ORM model.

Managers and admins create entries; all roles can read.
"""
import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    LargeBinary,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.base import TimestampMixin, UUIDMixin


class CalendarEventType(str, enum.Enum):
    holiday = "holiday"
    cdc_holiday = "cdc_holiday"
    natural_hazard = "natural_hazard"
    working_day = "working_day"
    event = "event"


class CalendarEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "company_calendar_events"

    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    event_type: Mapped[CalendarEventType] = mapped_column(
        SAEnum(CalendarEventType, name="calendar_event_type",
               values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        server_default=text("'holiday'"),
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    # selectin: a page of events costs one extra query, never one per event.
    artwork: Mapped["CalendarEventArtwork | None"] = relationship(
        lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )


class CalendarEventArtwork(TimestampMixin, Base):
    """The optional picture or GIF shown for a calendar event (migration 0092).

    `event_id` is the primary key, so an event has at most one and replacing it
    overwrites the row; the foreign key cascades, so it goes with its event.
    """

    __tablename__ = "calendar_event_artwork"

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company_calendar_events.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Deferred: only the download endpoint ever loads the bytes.
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, deferred=True)
    content_type: Mapped[str] = mapped_column(String(20), nullable=False)
    byte_size: Mapped[int] = mapped_column(nullable=False)
    width: Mapped[int] = mapped_column(nullable=False)
    height: Mapped[int] = mapped_column(nullable=False)
    is_animated: Mapped[bool] = mapped_column(nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
