"""File routes: create, upload (local mode), list, delete, share."""

from __future__ import annotations

import logging
import secrets
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, UploadFile, status

from ..auth import User, current_user
from ..models import (
    CreateFileRequest,
    CreateFileResponse,
    ErrorResponse,
    FileListResponse,
    FileOut,
    ShareRequest,
    ShareResponse,
    UploadInstructions,
)
from ..processing import UploadRejectedError, process_upload, validate_declared
from ..services import Services
from ..storage import FileRecord, ShareLink, blob_key
from ..storage.util import safe_filename

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/files", tags=["files"])

FileId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$", description="File id")]
NOT_FOUND = {404: {"model": ErrorResponse}}
MULTIPART_OVERHEAD = 64 * 1024


def get_services(request: Request) -> Services:
    return request.app.state.services


def api_base_url(request: Request, services: Services) -> str:
    return (services.settings.public_api_url or str(request.base_url)).rstrip("/")


def _owned_file(services: Services, user: User, file_id: str) -> FileRecord:
    record = services.metadata.get_file(user.id, file_id)
    if record is None:
        # Same answer whether the file does not exist or belongs to someone else.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return record


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=CreateFileResponse,
    responses={413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}},
)
def create_file(
    body: CreateFileRequest,
    request: Request,
    user: User = Depends(current_user),
    services: Services = Depends(get_services),
) -> CreateFileResponse:
    """Register a file and get where to upload its bytes."""
    try:
        content_type = validate_declared(body.content_type, body.size, services.settings)
    except UploadRejectedError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc

    file_id = uuid.uuid4().hex
    record = FileRecord(
        file_id=file_id,
        owner_id=user.id,
        filename=safe_filename(body.filename),
        content_type=content_type,
        size=body.size,
        status="pending",
        created_at=datetime.now(UTC).isoformat(),
    )
    services.metadata.put_file(record)
    target = services.blobs.create_upload_target(
        record.key,
        content_type,
        body.size,
        api_upload_url=f"{api_base_url(request, services)}/api/files/{file_id}/content",
    )
    log.info("file created", extra={"file_id": file_id, "size": body.size})
    return CreateFileResponse(
        file_id=file_id,
        upload=UploadInstructions(
            url=target.url, method="POST", fields=target.fields, target=target.target
        ),
    )


@router.post(
    "/{file_id}/content",
    response_model=FileOut,
    responses={**NOT_FOUND, 409: {"model": ErrorResponse}, 413: {"model": ErrorResponse}},
)
def upload_content(
    file_id: FileId,
    file: UploadFile,
    request: Request,
    user: User = Depends(current_user),
    services: Services = Depends(get_services),
) -> FileOut:
    """Local mode only: receive the file bytes, then check them like the AWS worker does."""
    from ..storage.local import LocalBlobStore, UploadTooLargeError

    blobs = services.blobs
    if not isinstance(blobs, LocalBlobStore):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    record = _owned_file(services, user, file_id)
    if record.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "File was already uploaded")

    content_length = int(request.headers.get("content-length") or 0)
    if content_length > record.size + MULTIPART_OVERHEAD:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Upload is larger than declared")
    key = blob_key(user.id, file_id)
    try:
        # Like the S3 policy, the stored type is the declared one, not what the client sends now.
        blobs.save(key, file.file, record.content_type, max_bytes=record.size)
    except UploadTooLargeError as exc:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, "Upload is larger than declared"
        ) from exc

    process_upload(blobs, services.metadata, services.settings, user.id, file_id)
    return FileOut.from_record(_owned_file(services, user, file_id))


@router.get("", response_model=FileListResponse)
def list_files(
    user: User = Depends(current_user),
    services: Services = Depends(get_services),
) -> FileListResponse:
    """The current user's files, newest first."""
    records = services.metadata.list_files(user.id)
    return FileListResponse(files=[FileOut.from_record(r) for r in records])


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_file(
    file_id: FileId,
    user: User = Depends(current_user),
    services: Services = Depends(get_services),
) -> None:
    """Delete the file, its record and all of its share links."""
    record = _owned_file(services, user, file_id)
    services.blobs.delete(record.key)
    services.metadata.delete_file(user.id, file_id)
    log.info("file deleted", extra={"file_id": file_id})


@router.post(
    "/{file_id}/share",
    status_code=status.HTTP_201_CREATED,
    response_model=ShareResponse,
    responses={**NOT_FOUND, 409: {"model": ErrorResponse}},
)
def share_file(
    file_id: FileId,
    request: Request,
    body: ShareRequest | None = None,
    user: User = Depends(current_user),
    services: Services = Depends(get_services),
) -> ShareResponse:
    """Create a share link that expires after ttl_hours (default LINK_TTL_HOURS, max 168)."""
    record = _owned_file(services, user, file_id)
    if record.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only ready files can be shared")

    ttl_hours = (body.ttl_hours if body else None) or services.settings.link_ttl_hours
    expires_at = int(time.time()) + ttl_hours * 3600
    token = secrets.token_urlsafe(24)
    services.metadata.put_share(
        ShareLink(
            token=token,
            file_id=file_id,
            owner_id=user.id,
            expires_at=expires_at,
            created_at=datetime.now(UTC).isoformat(),
        )
    )
    log.info("share link created", extra={"file_id": file_id, "ttl_hours": ttl_hours})

    # Subscribe the owner's email to their download notifications. A problem here
    # must never stop the link from being created.
    try:
        notifications = services.notifier.ensure_owner_subscribed(user.id)
    except Exception:
        log.exception("could not subscribe the owner to download notifications")
        notifications = "unavailable"

    return ShareResponse(
        token=token,
        url=f"{api_base_url(request, services)}/api/s/{token}",
        expires_at=datetime.fromtimestamp(expires_at, UTC),
        notifications=notifications,
    )
