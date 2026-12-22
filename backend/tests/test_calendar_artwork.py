"""Holiday artwork (migration 0092): upload, retrieval, replacement, removal,
permissions, content validation and clean-up."""
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import event as sa_event, text

from app.core.config import settings
from app.core.database import engine
from app.main import create_app
from app.modules.users.models import UserRole

BASE = "/api/v1/calendar-events"


def _image(fmt: str, size=(40, 30), colour="red") -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, colour).save(buf, fmt)
    return buf.getvalue()


def _gif(frames: int = 3, size=(40, 30)) -> bytes:
    images = [Image.new("RGB", size, (i * 60 % 256, 0, 0)) for i in range(frames)]
    buf = BytesIO()
    images[0].save(buf, "GIF", save_all=True, append_images=images[1:], duration=80, loop=0)
    return buf.getvalue()


@pytest.fixture()
def pm(auth_header):
    return auth_header("pm@example.com", role=UserRole.project_manager)


@pytest.fixture()
def employee(auth_header):
    return auth_header("emp@example.com")


@pytest.fixture()
def holiday(client, pm):
    res = client.post(
        BASE,
        json={"event_date": "2027-01-15", "title": "Pongal", "event_type": "holiday",
              "description": "Harvest festival"},
        headers=pm,
    )
    assert res.status_code == 201, res.text
    return res.json()


def _put(client, holiday, headers, content, name="art.png", mime="image/png"):
    return client.put(
        f"{BASE}/{holiday['id']}/artwork",
        files={"file": (name, content, mime)},
        headers=headers,
    )


def _rows(db) -> int:
    return db.execute(text("SELECT count(*) FROM calendar_event_artwork")).scalar_one()


# --- upload and retrieval --------------------------------------------------
@pytest.mark.parametrize(
    "fmt,name,mime",
    [
        ("PNG", "a.png", "image/png"),
        ("JPEG", "a.jpg", "image/jpeg"),
        ("JPEG", "A.JPEG", "image/jpeg"),
        ("WEBP", "a.webp", "image/webp"),
    ],
)
def test_upload_and_retrieve(client, pm, employee, holiday, fmt, name, mime):
    content = _image(fmt)
    res = _put(client, holiday, pm, content, name, mime)
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["content_type"], body["width"], body["height"]) == (mime, 40, 30)
    assert body["byte_size"] == len(content)
    assert body["is_animated"] is False

    # Everyone who can see the calendar can see the picture.
    got = client.get(f"{BASE}/{holiday['id']}/artwork", headers=employee)
    assert got.status_code == 200
    assert got.content == content
    assert got.headers["content-type"] == mime
    assert got.headers["x-content-type-options"] == "nosniff"


def test_animated_gif_keeps_every_frame(client, pm, holiday):
    content = _gif(3)
    res = _put(client, holiday, pm, content, "a.gif", "image/gif")
    assert res.status_code == 200, res.text
    assert res.json()["is_animated"] is True
    got = client.get(f"{BASE}/{holiday['id']}/artwork", headers=pm).content
    assert got == content
    assert Image.open(BytesIO(got)).n_frames == 3


def test_unchanged_artwork_is_not_sent_again(client, pm, holiday):
    _put(client, holiday, pm, _image("PNG"))
    url = f"{BASE}/{holiday['id']}/artwork"
    etag = client.get(url, headers=pm).headers["etag"]
    again = client.get(url, headers={**pm, "If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""

    _put(client, holiday, pm, _image("PNG", colour="blue"))
    assert client.get(url, headers={**pm, "If-None-Match": etag}).status_code == 200


def test_artwork_missing_or_unknown_holiday_is_404(client, pm, holiday):
    unknown = {"id": "00000000-0000-0000-0000-000000000000"}
    assert client.get(f"{BASE}/{holiday['id']}/artwork", headers=pm).status_code == 404
    assert client.delete(f"{BASE}/{holiday['id']}/artwork", headers=pm).status_code == 404
    assert _put(client, unknown, pm, _image("PNG")).status_code == 404


def test_artwork_survives_an_application_restart(client, pm, holiday):
    content = _gif()
    _put(client, holiday, pm, content, "a.gif", "image/gif")
    engine.dispose()  # drop every connection, then serve from a brand-new app
    fresh = TestClient(create_app())
    assert fresh.get(f"{BASE}/{holiday['id']}/artwork", headers=pm).content == content


# --- rejection -------------------------------------------------------------
@pytest.mark.parametrize(
    "name,mime",
    [
        ("a.svg", "image/svg+xml"),
        ("a.bmp", "image/bmp"),
        ("a.exe", "application/octet-stream"),
        ("a.png.php", "image/png"),
        ("a", "image/png"),
        ("a.png", "text/html"),
        ("a.png", "image/gif"),  # name and MIME type disagree
    ],
)
def test_unsupported_types_are_rejected(client, db, pm, holiday, name, mime):
    res = _put(client, holiday, pm, _image("PNG"), name, mime)
    assert res.status_code == 415, res.text
    assert res.json()["error"]["code"] == "unsupported_file_type"
    assert _rows(db) == 0


@pytest.mark.parametrize(
    "content,name,mime",
    [
        (b"<?php system($_GET['c']); ?>", "a.png", "image/png"),
        (b"<script>alert(1)</script>", "a.gif", "image/gif"),
        (b"GIF89a<script>alert(1)</script>", "a.gif", "image/gif"),
        (_image("JPEG"), "a.png", "image/png"),  # real picture, wrong type
        (_image("BMP"), "a.png", "image/png"),
        (_image("PNG", (200, 200))[:-40], "a.png", "image/png"),  # truncated
        (_image("JPEG", (200, 200))[:400], "a.jpg", "image/jpeg"),
        (b"", "a.png", "image/png"),
    ],
)
def test_spoofed_or_damaged_content_is_rejected(client, db, pm, holiday, content, name, mime):
    res = _put(client, holiday, pm, content, name, mime)
    assert res.status_code == 422, res.text
    assert res.json()["error"]["code"] == "invalid_image"
    assert _rows(db) == 0


def test_size_limit_is_exact_and_configurable(client, db, pm, holiday, monkeypatch):
    content = _image("PNG")
    monkeypatch.setattr(settings, "HOLIDAY_ARTWORK_MAX_BYTES", len(content) - 1)
    res = _put(client, holiday, pm, content)
    assert res.status_code == 413, res.text
    assert res.json()["error"]["code"] == "file_too_large"
    assert _rows(db) == 0

    monkeypatch.setattr(settings, "HOLIDAY_ARTWORK_MAX_BYTES", len(content))
    assert _put(client, holiday, pm, content).status_code == 200


def test_oversized_body_is_cut_off_at_the_default_limit(client, db, pm, holiday):
    assert settings.HOLIDAY_ARTWORK_MAX_BYTES == 1024 * 1024
    assert _put(client, holiday, pm, b"x" * (3 * 1024 * 1024)).status_code == 413
    assert _rows(db) == 0


def test_huge_dimensions_and_frame_bombs_are_rejected(client, pm, holiday):
    side = settings.HOLIDAY_ARTWORK_MAX_DIMENSION
    wide = _put(client, holiday, pm, _image("PNG", (side + 1, 1)))
    assert wide.status_code == 422, wide.text
    # 30 frames of 2000 x 2000: small on the wire, 120 million pixels to draw.
    bomb = _gif(30, (2000, 2000))
    assert len(bomb) < settings.HOLIDAY_ARTWORK_MAX_BYTES
    res = _put(client, holiday, pm, bomb, "a.gif", "image/gif")
    assert res.status_code == 422, res.text


def test_missing_file_part_is_rejected(client, pm, holiday):
    url = f"{BASE}/{holiday['id']}/artwork"
    assert client.put(url, headers=pm).status_code == 422
    assert client.put(url, data={"file": "text"}, headers=pm).status_code == 422


def test_file_name_is_never_used_as_a_path(client, pm, holiday):
    res = _put(client, holiday, pm, _image("PNG"), "../../../etc/cron.d/x.png")
    assert res.status_code == 200
    assert "etc" not in res.text and "name" not in res.text


# --- permissions -----------------------------------------------------------
def test_only_holiday_managers_can_change_artwork(client, db, pm, employee, holiday):
    url = f"{BASE}/{holiday['id']}/artwork"
    assert _put(client, holiday, employee, _image("PNG")).status_code == 403
    # Refused before the body is judged at all.
    assert _put(client, holiday, employee, b"x" * (3 * 1024 * 1024)).status_code == 403
    assert _rows(db) == 0

    original = _image("PNG")
    _put(client, holiday, pm, original)
    assert _put(client, holiday, employee, _image("PNG", colour="blue")).status_code == 403
    assert client.delete(url, headers=employee).status_code == 403
    assert client.get(url, headers=employee).content == original


def test_every_artwork_route_needs_a_login(client, holiday):
    url = f"{BASE}/{holiday['id']}/artwork"
    assert _put(client, holiday, {}, _image("PNG")).status_code == 401
    assert client.get(url).status_code == 401
    assert client.delete(url).status_code == 401


# --- replacement, removal and clean-up -------------------------------------
def test_replacement_overwrites_the_previous_picture(client, db, pm, holiday):
    _put(client, holiday, pm, _image("PNG"))
    replacement = _gif()
    res = _put(client, holiday, pm, replacement, "b.gif", "image/gif")
    assert res.status_code == 200, res.text
    assert _rows(db) == 1
    got = client.get(f"{BASE}/{holiday['id']}/artwork", headers=pm)
    assert got.content == replacement and got.headers["content-type"] == "image/gif"


def test_failed_replacement_keeps_the_current_picture(client, pm, holiday):
    original = _image("PNG")
    _put(client, holiday, pm, original)
    assert _put(client, holiday, pm, b"broken").status_code == 422
    assert client.get(f"{BASE}/{holiday['id']}/artwork", headers=pm).content == original


def test_removal_leaves_the_holiday_intact(client, db, pm, holiday):
    _put(client, holiday, pm, _image("PNG"))
    assert client.delete(f"{BASE}/{holiday['id']}/artwork", headers=pm).status_code == 204
    assert _rows(db) == 0
    assert client.get(f"{BASE}/{holiday['id']}", headers=pm).json() == holiday


def test_deleting_the_holiday_deletes_its_artwork(client, db, pm, holiday):
    _put(client, holiday, pm, _image("PNG"))
    assert client.delete(f"{BASE}/{holiday['id']}", headers=pm).status_code == 204
    assert _rows(db) == 0


# --- existing holiday API --------------------------------------------------
def test_editing_a_holiday_keeps_its_artwork(client, pm, holiday):
    art = _put(client, holiday, pm, _image("PNG")).json()
    res = client.patch(f"{BASE}/{holiday['id']}", json={"title": "Thai Pongal"}, headers=pm)
    assert res.status_code == 200, res.text
    assert res.json()["title"] == "Thai Pongal"
    assert res.json()["artwork"] == art


def test_listing_describes_artwork_without_loading_the_bytes(client, pm, holiday):
    client.post(BASE, json={"event_date": "2027-01-26", "title": "Republic Day"}, headers=pm)
    art = _put(client, holiday, pm, _image("PNG")).json()

    statements: list[str] = []

    def _capture(conn, cursor, statement, *args):
        statements.append(statement)

    sa_event.listen(engine, "before_cursor_execute", _capture)
    try:
        res = client.get(f"{BASE}?from=2027-01-01&to=2027-12-31", headers=pm)
    finally:
        sa_event.remove(engine, "before_cursor_execute", _capture)

    items = {i["title"]: i for i in res.json()["items"]}
    assert items["Pongal"]["artwork"] == art
    assert items["Republic Day"]["artwork"] is None
    artwork_reads = [s for s in statements if "calendar_event_artwork" in s]
    assert len(artwork_reads) == 1  # one query for the page, not one per holiday
    assert "calendar_event_artwork.content " not in artwork_reads[0]
    assert "calendar_event_artwork.content," not in artwork_reads[0]



# --- automatic clean-up ----------------------------------------------------
def test_cutoff_keeps_two_full_months_after_the_holiday_month():
    from datetime import date

    from app.modules.calendar.service import artwork_cutoff

    assert artwork_cutoff(date(2027, 3, 1), 2) == date(2027, 1, 1)
    assert artwork_cutoff(date(2027, 2, 28), 2) == date(2026, 12, 1)
    assert artwork_cutoff(date(2027, 1, 15), 2) == date(2026, 11, 1)
    assert artwork_cutoff(date(2027, 1, 15), 0) == date(2027, 1, 1)


def test_cleanup_deletes_only_expired_pictures_and_keeps_every_holiday(client, pm, db):
    from datetime import date

    from app.modules.calendar.service import delete_expired_artwork

    ids = {}
    for title, day in [("Christmas", "2026-12-25"), ("Pongal", "2027-01-14"),
                       ("Diwali", "2027-10-29")]:
        res = client.post(BASE, json={"event_date": day, "title": title}, headers=pm)
        ids[title] = res.json()["id"]
        assert _put(client, {"id": ids[title]}, pm, _gif(), "a.gif", "image/gif").status_code == 200

    # The last day of February: December's picture is still kept.
    assert delete_expired_artwork(today=date(2027, 2, 28)) == 0
    # 1 March: Christmas goes, Pongal (January) and the coming Diwali stay.
    assert delete_expired_artwork(today=date(2027, 3, 1)) == 1
    db.expire_all()
    assert _rows(db) == 2
    # Running again changes nothing.
    assert delete_expired_artwork(today=date(2027, 3, 1)) == 0

    events = {e["title"]: e for e in client.get(BASE, headers=pm).json()["items"]}
    assert set(events) == {"Christmas", "Pongal", "Diwali"}
    assert events["Christmas"]["artwork"] is None
    assert events["Pongal"]["artwork"] is not None
    gone = client.get(f"{BASE}/{ids['Christmas']}/artwork", headers=pm)
    assert gone.status_code == 404


def test_cleanup_is_scheduled_nightly():
    from app.core.celery_app import HOLIDAY_ARTWORK_CLEANUP_TASK, celery_app
    import app.tasks.periodic_tasks  # noqa: F401 - registers the task

    entry = celery_app.conf.beat_schedule["holiday-artwork-cleanup"]
    assert entry["task"] == HOLIDAY_ARTWORK_CLEANUP_TASK
    assert HOLIDAY_ARTWORK_CLEANUP_TASK in celery_app.tasks
