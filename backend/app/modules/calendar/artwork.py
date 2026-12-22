"""Reading and validating an uploaded holiday picture.

Nothing the client says is trusted: the file name and MIME type must be on the
allow-list AND agree with what the bytes really decode to. The file name is only
ever read for its extension - it is never stored and never becomes a path. The
original bytes are kept (no re-encoding), so an animated GIF stays animated.
"""
import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePath

from fastapi import Request
from starlette.datastructures import UploadFile

from app.core.config import settings
from app.shared.errors import AppError

_MIME_BY_EXTENSION = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
# MPO is what Pillow calls the JPEGs many phones write (a JPEG with extra
# embedded previews). Browsers show it as the plain JPEG it starts with.
_MIME_BY_FORMAT = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "MPO": "image/jpeg",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}

# Decoding budget across every frame. A tiny file can declare thousands of huge
# frames; this bounds the work one upload can cause here and in a browser.
_MAX_TOTAL_PIXELS = 100_000_000

# Room for the multipart boundaries and headers around the file itself.
_MULTIPART_OVERHEAD = 16 * 1024


@dataclass(frozen=True)
class ValidatedArtwork:
    content: bytes
    content_type: str
    width: int
    height: int
    is_animated: bool
    sha256: str


def _too_large() -> AppError:
    limit = settings.HOLIDAY_ARTWORK_MAX_BYTES
    return AppError(
        "file_too_large",
        f"The picture must be {limit / (1024 * 1024):g} MB or smaller.",
        413,
        {"max_bytes": limit},
    )


def _unsupported() -> AppError:
    return AppError(
        "unsupported_file_type", "Use a PNG, JPG, WebP or GIF picture.", 415
    )


def _invalid(message: str) -> AppError:
    return AppError("invalid_image", message, 422)


async def read_upload(request: Request) -> tuple[str, str, bytes]:
    """The `file` part of a multipart body, as (file name, MIME type, bytes).

    The body is counted as it arrives and dropped at the limit, so an oversized
    upload is never buffered whole. (A declared `UploadFile` parameter would be
    read in full before any check, including the caller's permission, could run.)
    """
    limit = settings.HOLIDAY_ARTWORK_MAX_BYTES + _MULTIPART_OVERHEAD
    received = 0

    async def capped_receive():
        nonlocal received
        message = await request.receive()
        received += len(message.get("body", b""))
        if received > limit:
            raise _too_large()
        return message

    capped = Request(request.scope, capped_receive)
    async with capped.form(max_files=1, max_fields=1) as form:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise AppError("validation_error", "Attach the picture as `file`.", 422)
        return upload.filename or "", upload.content_type or "", await upload.read()


def validate(filename: str, content_type: str, content: bytes) -> ValidatedArtwork:
    if len(content) > settings.HOLIDAY_ARTWORK_MAX_BYTES:
        raise _too_large()

    expected = _MIME_BY_EXTENSION.get(PurePath(filename).suffix.lower())
    if expected is None or content_type.lower() != expected:
        raise _unsupported()

    # Imported here so that a server deployed without the new requirement loses
    # only this one feature, not the whole API.
    from PIL import Image

    max_side = settings.HOLIDAY_ARTWORK_MAX_DIMENSION
    try:
        with Image.open(BytesIO(content), formats=("PNG", "JPEG", "WEBP", "GIF")) as image:
            actual = _MIME_BY_FORMAT.get(image.format or "")
            width, height = image.size
            # Header facts first: nothing is decoded until the size is known safe.
            if max(width, height) > max_side:
                raise _invalid(
                    f"The picture must be at most {max_side} x {max_side} pixels."
                )
            frames = 1 if image.format == "MPO" else getattr(image, "n_frames", 1)
            if width * height * frames > _MAX_TOTAL_PIXELS:
                raise _invalid("The animation has too many frames. Use a smaller one.")
            for index in range(frames):
                image.seek(index)
                image.load()
    except AppError:
        raise
    except Exception as exc:
        # Decoders fail in many ways on hostile or broken bytes (OSError,
        # SyntaxError, ValueError, struct.error, ...). All mean the same here.
        raise _invalid("This file is not a valid picture, or it is damaged.") from exc

    if actual != expected:
        raise _invalid("The file's contents do not match its type.")

    return ValidatedArtwork(
        content=content,
        content_type=actual,
        width=width,
        height=height,
        is_animated=frames > 1,
        sha256=hashlib.sha256(content).hexdigest(),
    )
