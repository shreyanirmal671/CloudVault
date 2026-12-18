"""Upload validation and processing.

Shared by the API (local mode runs it right after an upload) and the S3 upload worker
(AWS mode runs it from an EventBridge event), so the rules live in one place.
"""

from __future__ import annotations

import codecs
import logging
from dataclasses import dataclass

from .config import Settings
from .storage import BlobStore, FileStatus, MetadataStore, blob_key

log = logging.getLogger(__name__)

SNIFF_BYTES = 4096

# Browsers report some types under other names (e.g. zip on Windows).
CONTENT_TYPE_ALIASES = {
    "application/x-zip-compressed": "application/zip",
    "application/x-zip": "application/zip",
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
}

# Magic bytes for the types we know how to check. Types not listed here are
# accepted on the declared type alone.
_ZIP_MAGIC = (b"PK\x03\x04", b"PK\x05\x06")
MAGIC = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "application/zip": _ZIP_MAGIC,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": _ZIP_MAGIC,
}


class UploadRejectedError(ValueError):
    """The declared upload is not allowed. `status_code` is the HTTP status to return."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


def normalize_content_type(content_type: str) -> str:
    base = content_type.split(";", 1)[0].strip().lower()
    return CONTENT_TYPE_ALIASES.get(base, base)


def validate_declared(content_type: str, size: int, settings: Settings) -> str:
    """Check what the client says it will upload. Returns the normalized content type."""
    normalized = normalize_content_type(content_type)
    if normalized not in settings.allowed_content_types:
        raise UploadRejectedError("File type is not allowed", 415)
    if size <= 0:
        raise UploadRejectedError("File is empty", 422)
    if size > settings.max_upload_bytes:
        raise UploadRejectedError(f"File is larger than {settings.max_upload_mb} MB", 413)
    return normalized


@dataclass
class CheckResult:
    status: FileStatus
    reason: str | None = None


def check_content(
    *,
    declared_type: str,
    stored_type: str,
    size: int,
    head_bytes: bytes,
    settings: Settings,
) -> CheckResult:
    """Check the bytes that actually arrived against the type and size rules."""
    stored = normalize_content_type(stored_type)
    if stored != declared_type or stored not in settings.allowed_content_types:
        return CheckResult("rejected", "content type not allowed")
    if size <= 0:
        return CheckResult("rejected", "file is empty")
    if size > settings.max_upload_bytes:
        return CheckResult("rejected", "file too large")
    if stored in MAGIC:
        if not head_bytes.startswith(MAGIC[stored]):
            return CheckResult("rejected", "file content does not match its type")
    elif stored == "text/plain" and not _looks_like_text(head_bytes):
        return CheckResult("rejected", "file content does not match its type")
    return CheckResult("ready")


def _looks_like_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        # Incremental decoder: a multi-byte character cut at the end is fine.
        codecs.getincrementaldecoder("utf-8")().decode(data, final=False)
    except UnicodeDecodeError:
        return False
    return True


def process_upload(
    blobs: BlobStore, metadata: MetadataStore, settings: Settings, owner_id: str, file_id: str
) -> FileStatus | None:
    """Check an uploaded blob, tag it and update its record. Idempotent.

    Returns the new status, or None if there is no record for the file (deleted).
    """
    record = metadata.get_file(owner_id, file_id)
    if record is None:
        log.warning("no record for uploaded file", extra={"file_id": file_id})
        return None
    if record.status != "pending":
        log.info("file already processed", extra={"file_id": file_id, "status": record.status})
        return record.status

    key = blob_key(owner_id, file_id)
    info = blobs.head(key)
    if info is None:
        log.warning("uploaded blob not found", extra={"file_id": file_id})
        return "pending"

    with blobs.open(key) as stream:
        head_bytes = stream.read(SNIFF_BYTES)

    result = check_content(
        declared_type=record.content_type,
        stored_type=info.content_type,
        size=info.size,
        head_bytes=head_bytes,
        settings=settings,
    )
    blobs.tag(key, result.status)
    metadata.update_file(
        owner_id, file_id, status=result.status, size=info.size, reject_reason=result.reason
    )
    log.info(
        "upload processed",
        extra={"file_id": file_id, "status": result.status, "reason": result.reason},
    )
    return result.status
