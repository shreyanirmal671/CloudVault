"""Upload worker tests (moto S3 + DynamoDB)."""

from __future__ import annotations

from datetime import UTC, datetime

import boto3
import pytest

import workers.upload_processor as worker
from app.services import build_services
from app.storage import FileRecord

from .conftest import BUCKET, PDF_BYTES, PNG_BYTES, REGION, aws_settings, s3_created_event

FILE_ID = "0123456789abcdef0123456789abcdef"
KEY = f"uploads/alice/{FILE_ID}"


@pytest.fixture
def services(aws):
    return build_services(aws_settings())


def _register(services, content_type: str = "application/pdf", size: int = len(PDF_BYTES)) -> None:
    services.metadata.put_file(
        FileRecord(
            file_id=FILE_ID,
            owner_id="alice",
            filename="file",
            content_type=content_type,
            size=size,
            status="pending",
            created_at=datetime.now(UTC).isoformat(),
        )
    )


def _put(data: bytes, content_type: str) -> None:
    boto3.client("s3", region_name=REGION).put_object(
        Bucket=BUCKET, Key=KEY, Body=data, ContentType=content_type
    )


def _tags() -> list[dict]:
    return boto3.client("s3", region_name=REGION).get_object_tagging(Bucket=BUCKET, Key=KEY)[
        "TagSet"
    ]


def test_valid_upload_becomes_ready(services) -> None:
    _register(services)
    _put(PDF_BYTES, "application/pdf")

    result = worker.handler(s3_created_event(KEY), None, services=services)

    assert result == {"status": "ready", "file_id": FILE_ID}
    assert _tags() == [{"Key": "status", "Value": "ready"}]
    record = services.metadata.get_file("alice", FILE_ID)
    assert record.status == "ready"
    assert record.reject_reason is None


def test_content_not_matching_type_is_rejected(services) -> None:
    _register(services, content_type="image/png")
    _put(PDF_BYTES, "image/png")

    result = worker.handler(s3_created_event(KEY), None, services=services)

    assert result["status"] == "rejected"
    assert _tags() == [{"Key": "status", "Value": "rejected"}]
    record = services.metadata.get_file("alice", FILE_ID)
    assert record.status == "rejected"
    assert record.reject_reason == "file content does not match its type"


def test_stored_type_different_from_declared_is_rejected(services) -> None:
    _register(services, content_type="image/png")
    _put(PNG_BYTES, "text/html")
    assert worker.handler(s3_created_event(KEY), services=services)["status"] == "rejected"


def test_too_large_object_is_rejected(services) -> None:
    services.settings.max_upload_mb = 1
    _register(services)
    _put(b"%PDF-" + b"0" * (1024 * 1024 + 1), "application/pdf")
    worker.handler(s3_created_event(KEY), services=services)
    assert services.metadata.get_file("alice", FILE_ID).reject_reason == "file too large"


def test_processing_is_idempotent(services) -> None:
    _register(services)
    _put(PDF_BYTES, "application/pdf")
    first = worker.handler(s3_created_event(KEY), services=services)
    second = worker.handler(s3_created_event(KEY), services=services)
    assert first == second == {"status": "ready", "file_id": FILE_ID}


def test_object_without_record_is_deleted(services) -> None:
    _put(PDF_BYTES, "application/pdf")
    result = worker.handler(s3_created_event(KEY), services=services)
    assert result["status"] == "orphan_deleted"
    s3 = boto3.client("s3", region_name=REGION)
    assert s3.list_objects_v2(Bucket=BUCKET).get("KeyCount", 0) == 0


def test_record_without_object_stays_pending(services) -> None:
    _register(services)
    assert worker.handler(s3_created_event(KEY), services=services)["status"] == "pending"


@pytest.mark.parametrize(
    "event",
    [
        {
            "detail-type": "Object Deleted",
            "detail": {"bucket": {"name": BUCKET}, "object": {"key": KEY}},
        },
        {"detail-type": "Object Created", "detail": {}},
        s3_created_event("other/prefix/file.txt"),
        s3_created_event(KEY, bucket="someone-elses-bucket"),
    ],
)
def test_unrelated_events_are_ignored(services, event) -> None:
    assert worker.handler(event, services=services)["status"] == "ignored"


def test_unexpected_errors_are_raised_for_the_dlq(services, monkeypatch) -> None:
    _register(services)
    _put(PDF_BYTES, "application/pdf")

    def broken(*args, **kwargs):
        raise RuntimeError("DynamoDB is down")

    monkeypatch.setattr(services.metadata, "update_file", broken)
    with pytest.raises(RuntimeError):
        worker.handler(s3_created_event(KEY), services=services)


def test_default_services_come_from_environment(aws, monkeypatch) -> None:
    from app.config import get_settings

    for name, value in {
        "STORAGE_BACKEND": "aws",
        "S3_BUCKET": BUCKET,
        "DYNAMODB_TABLE": "cloudvault-test",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    monkeypatch.setattr(worker, "_services", None)
    try:
        assert worker._get_services().settings.s3_bucket == BUCKET
    finally:
        get_settings.cache_clear()


def test_worker_refuses_local_mode(monkeypatch) -> None:
    from app.config import get_settings

    monkeypatch.setenv("STORAGE_BACKEND", "local")
    get_settings.cache_clear()
    monkeypatch.setattr(worker, "_services", None)
    try:
        with pytest.raises(RuntimeError):
            worker._get_services()
    finally:
        get_settings.cache_clear()
