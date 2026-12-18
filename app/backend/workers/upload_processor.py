"""Upload worker: Lambda handler for S3 "Object Created" events delivered by EventBridge.

For each new object it checks the type and size (same rules as the API, see
app.processing), tags the object status=ready|rejected and updates DynamoDB.
Unexpected errors are raised so the event can be retried and then sent to a
dead-letter queue.

Image CMD: workers.upload_processor.handler
"""

from __future__ import annotations

import logging
from typing import Any

from app.config import get_settings
from app.logging_config import configure_logging
from app.processing import process_upload
from app.services import Services, build_services
from app.storage import parse_blob_key

configure_logging()
log = logging.getLogger("cloudvault.worker")

_services: Services | None = None


def _get_services() -> Services:
    global _services  # reused across warm Lambda invocations
    if _services is None:
        settings = get_settings()
        if settings.storage_backend != "aws":
            raise RuntimeError("The upload worker needs STORAGE_BACKEND=aws")
        _services = build_services(settings)
    return _services


def handler(event: dict[str, Any], context: Any = None, *, services: Services | None = None):
    services = services or _get_services()
    detail = event.get("detail") or {}
    bucket = (detail.get("bucket") or {}).get("name")
    key = (detail.get("object") or {}).get("key")

    if event.get("detail-type") != "Object Created" or not bucket or not key:
        log.warning(
            "ignored event: not an S3 Object Created event", extra={"event_id": event.get("id")}
        )
        return {"status": "ignored", "reason": "unsupported event"}

    expected_bucket = getattr(services.blobs, "bucket", None)
    if expected_bucket and bucket != expected_bucket:
        log.warning("ignored event for another bucket", extra={"bucket": bucket})
        return {"status": "ignored", "reason": "other bucket"}

    parsed = parse_blob_key(key)
    if parsed is None:
        log.warning("ignored object outside uploads/", extra={"key": key})
        return {"status": "ignored", "reason": "unexpected key"}

    owner_id, file_id = parsed
    status = process_upload(services.blobs, services.metadata, services.settings, owner_id, file_id)
    if status is None:
        # The record is gone (file deleted, or never registered): drop the orphan object.
        services.blobs.delete(key)
        return {"status": "orphan_deleted", "file_id": file_id}
    return {"status": status, "file_id": file_id}
