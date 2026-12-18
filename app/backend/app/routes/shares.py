"""Public download-by-link route (no login needed)."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterator
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse, StreamingResponse

from ..models import ErrorResponse
from ..services import Services
from ..storage.util import content_disposition
from .files import get_services

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/s", tags=["share links"])

TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
CHUNK_SIZE = 256 * 1024


@router.get(
    "/{token}",
    response_class=StreamingResponse,
    responses={
        200: {"description": "The file (local mode)"},
        302: {"description": "Redirect to a short-lived S3 download URL (AWS mode)"},
        404: {"model": ErrorResponse},
        410: {"model": ErrorResponse},
    },
)
def download_by_link(token: str, services: Services = Depends(get_services)):
    """Download a shared file. 404 if the link is unknown, 410 if it expired."""
    if not TOKEN_PATTERN.match(token):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    link = services.metadata.get_share(token)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    # DynamoDB TTL deletes expired items eventually (often hours later), so check here too.
    if link.expires_at <= int(time.time()):
        raise HTTPException(status.HTTP_410_GONE, "Link has expired")
    record = services.metadata.get_file(link.owner_id, link.file_id)
    if record is None or record.status != "ready":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")

    services.metadata.record_download(link)
    try:
        services.notifier.publish(
            f"CloudVault: {record.filename} was downloaded",
            {
                "event": "file_downloaded",
                "owner_id": record.owner_id,
                "file_id": record.file_id,
                "filename": record.filename,
                "downloaded_at": datetime.now(UTC).isoformat(),
                "link_expires_at": datetime.fromtimestamp(link.expires_at, UTC).isoformat(),
                "download_count": record.download_count + 1,
            },
        )
    except Exception:
        # A failed notification must not block the download.
        log.exception("download notification failed", extra={"file_id": record.file_id})

    log.info("shared file downloaded", extra={"file_id": record.file_id})
    url = services.blobs.download_url(record.key, record.filename, record.content_type)
    if url:
        return RedirectResponse(url, status_code=status.HTTP_302_FOUND)

    try:
        stream = services.blobs.open(record.key)
    except FileNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found") from exc

    def chunks() -> Iterator[bytes]:
        with stream:
            while chunk := stream.read(CHUNK_SIZE):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type=record.content_type,
        headers={
            "Content-Disposition": content_disposition(record.filename),
            "Content-Length": str(record.size),
            "Cache-Control": "no-store",
        },
    )
