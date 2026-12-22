"""Company Calendar endpoints.

  GET    /calendar-events          list events (all roles, filterable by from/to/type)
  POST   /calendar-events          create event (manager + admin)
  GET    /calendar-events/{id}     get single event (all roles)
  PATCH  /calendar-events/{id}     update event (manager + admin)
  DELETE /calendar-events/{id}     delete event (manager + admin)
  GET    /calendar-events/{id}/artwork  the event's picture or GIF (all roles)
  PUT    /calendar-events/{id}/artwork  attach or replace it (same rule as PATCH)
  DELETE /calendar-events/{id}/artwork  remove it, keeping the event (same rule)
"""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.core.deps import get_current_user
from app.modules.calendar import artwork as artwork_files, service
from app.modules.calendar.models import CalendarEventType
from app.modules.calendar.schemas import (
    CalendarEventArtworkOut,
    CalendarEventCreate,
    CalendarEventOut,
    CalendarEventPage,
    CalendarEventUpdate,
)
from app.modules.users.models import User

router = APIRouter(prefix="/calendar-events", tags=["calendar"])


@router.get("", response_model=CalendarEventPage)
def list_events(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    event_type: CalendarEventType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=366),
    offset: int = Query(default=0, ge=0),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventPage:
    rows, total = service.list_events(
        db,
        date_from=date_from,
        date_to=date_to,
        event_type=event_type,
        limit=limit,
        offset=offset,
    )
    return CalendarEventPage(
        items=[CalendarEventOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=CalendarEventOut, status_code=201)
def create_event(
    body: CalendarEventCreate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventOut:
    return CalendarEventOut.model_validate(service.create_event(db, current, body))


@router.get("/{event_id}", response_model=CalendarEventOut)
def get_event(
    event_id: uuid.UUID,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventOut:
    return CalendarEventOut.model_validate(service.get_event(db, event_id))


@router.patch("/{event_id}", response_model=CalendarEventOut)
def update_event(
    event_id: uuid.UUID,
    body: CalendarEventUpdate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventOut:
    return CalendarEventOut.model_validate(service.update_event(db, current, event_id, body))


@router.delete("/{event_id}", status_code=204)
def delete_event(
    event_id: uuid.UUID,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    service.delete_event(db, current, event_id)
    return Response(status_code=204)


def _calendar_manager(current: User = Depends(get_current_user)) -> User:
    service.assert_can_write(current)
    return current


async def _validated_artwork(
    request: Request, _: User = Depends(_calendar_manager)
) -> artwork_files.ValidatedArtwork:
    # Depends on _calendar_manager, so a caller without the right is refused
    # before a byte of the upload is read. Decoding is CPU work: off the loop.
    filename, content_type, content = await artwork_files.read_upload(request)
    return await run_in_threadpool(
        artwork_files.validate, filename, content_type, content
    )


@router.get("/{event_id}/artwork", response_class=Response)
def get_artwork(
    event_id: uuid.UUID,
    request: Request,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    artwork = service.get_artwork(db, event_id)
    etag = f'"{artwork.sha256}"'
    headers = {
        "ETag": etag,
        # The browser may keep a copy but must ask before reusing it, so a
        # replaced picture shows straight away; unchanged ones cost a 304.
        "Cache-Control": "private, no-cache",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(artwork.content, media_type=artwork.content_type, headers=headers)


@router.put(
    "/{event_id}/artwork",
    response_model=CalendarEventArtworkOut,
    # The body is read by hand (see read_upload), so describe it by hand too.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
def put_artwork(
    event_id: uuid.UUID,
    data: artwork_files.ValidatedArtwork = Depends(_validated_artwork),
    current: User = Depends(_calendar_manager),
    db: Session = Depends(get_db),
) -> CalendarEventArtworkOut:
    return CalendarEventArtworkOut.model_validate(
        service.set_artwork(db, current, event_id, data)
    )


@router.delete("/{event_id}/artwork", status_code=204)
def delete_artwork(
    event_id: uuid.UUID,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    service.delete_artwork(db, current, event_id)
    return Response(status_code=204)
