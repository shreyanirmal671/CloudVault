"""Unit tests for settings, validation helpers and storage helpers."""

from __future__ import annotations

import io
import json
import logging

import pytest
from pydantic import ValidationError

from app.config import DEFAULT_CONTENT_TYPES, Settings
from app.logging_config import JsonFormatter, request_id_var
from app.processing import check_content, normalize_content_type
from app.storage import blob_key, parse_blob_key
from app.storage.local import LocalBlobStore, UploadTooLargeError
from app.storage.util import content_disposition, safe_filename


def test_settings_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.storage_backend == "local"
    assert settings.auth_mode == "dev"
    assert settings.aws_region == "ap-south-1"
    assert settings.link_ttl_hours == 24
    assert settings.max_upload_bytes == 25 * 1024 * 1024
    assert settings.allowed_content_types == DEFAULT_CONTENT_TYPES


def test_settings_parse_comma_separated_lists(monkeypatch) -> None:
    monkeypatch.setenv("ALLOWED_CONTENT_TYPES", "Application/PDF, text/plain")
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example,https://b.example")
    monkeypatch.setenv("SNS_TOPIC_ARN", "")
    settings = Settings(_env_file=None)
    assert settings.allowed_content_types == ["application/pdf", "text/plain"]
    assert settings.cors_origins == ["https://a.example", "https://b.example"]
    assert settings.sns_topic_arn is None


@pytest.mark.parametrize(
    ("values", "missing"),
    [
        ({"storage_backend": "aws"}, "S3_BUCKET, DYNAMODB_TABLE"),
        ({"auth_mode": "cognito"}, "COGNITO_USER_POOL_ID, COGNITO_APP_CLIENT_ID"),
    ],
)
def test_settings_require_aws_values(values: dict, missing: str) -> None:
    with pytest.raises(ValidationError, match=missing):
        Settings(_env_file=None, **values)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("text/plain; charset=utf-8", "text/plain"),
        ("IMAGE/JPG", "image/jpeg"),
        ("application/x-zip-compressed", "application/zip"),
    ],
)
def test_normalize_content_type(raw: str, expected: str) -> None:
    assert normalize_content_type(raw) == expected


def test_check_content_accepts_unknown_but_allowed_types() -> None:
    settings = Settings(_env_file=None, allowed_content_types="text/csv")
    result = check_content(
        declared_type="text/csv",
        stored_type="text/csv",
        size=3,
        head_bytes=b"a,b",
        settings=settings,
    )
    assert result.status == "ready"


def test_check_content_rejects_empty_and_bad_utf8() -> None:
    settings = Settings(_env_file=None)
    empty = check_content(
        declared_type="text/plain",
        stored_type="text/plain",
        size=0,
        head_bytes=b"",
        settings=settings,
    )
    assert empty.reason == "file is empty"
    bad = check_content(
        declared_type="text/plain",
        stored_type="text/plain",
        size=2,
        head_bytes=b"\xff\xfe",
        settings=settings,
    )
    assert bad.status == "rejected"
    # A multi-byte character cut off at the end of the sniffed bytes is fine.
    cut = check_content(
        declared_type="text/plain",
        stored_type="text/plain",
        size=9,
        head_bytes="ab€".encode()[:-1],
        settings=settings,
    )
    assert cut.status == "ready"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\file.txt", "file.txt"),
        ('a<b>c:"d|e?f*.txt', "a_b_c__d_e_f_.txt"),
        ("...", "file"),
        ("x" * 300, "x" * 255),
    ],
)
def test_safe_filename(raw: str, expected: str) -> None:
    assert safe_filename(raw) == expected


def test_content_disposition_handles_unicode_and_quotes() -> None:
    header = content_disposition('résumé "final".pdf')
    assert header.startswith('attachment; filename="r_sum_ _final_.pdf"')
    assert "filename*=UTF-8''r%C3%A9sum%C3%A9%20%22final%22.pdf" in header


def test_blob_keys() -> None:
    file_id = "0" * 32
    assert parse_blob_key(blob_key("alice", file_id)) == ("alice", file_id)
    assert parse_blob_key("uploads/alice/../x") is None
    with pytest.raises(ValueError):
        blob_key("../evil", file_id)


def test_local_blob_store(tmp_path) -> None:
    store = LocalBlobStore(tmp_path)
    key = blob_key("alice", "a" * 32)
    assert store.head(key) is None
    assert store.save(key, io.BytesIO(b"hello"), "text/plain", max_bytes=5) == 5
    assert store.head(key).size == 5
    store.tag(key, "ready")
    assert store.tags(key) == {"status": "ready"}
    with pytest.raises(UploadTooLargeError):
        store.save(key, io.BytesIO(b"too long"), "text/plain", max_bytes=5)
    store.delete(key)
    store.delete(key)  # deleting twice is fine
    assert store.head(key) is None
    with pytest.raises(ValueError):
        store._path("../../outside")


def test_json_log_lines_include_request_id_and_extras() -> None:
    record = logging.makeLogRecord(
        {"msg": "hello %s", "args": ("world",), "levelname": "INFO", "name": "t"}
    )
    record.file_id = "abc"
    token = request_id_var.set("req-1")
    try:
        line = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert line["message"] == "hello world"
    assert line["request_id"] == "req-1"
    assert line["file_id"] == "abc"
