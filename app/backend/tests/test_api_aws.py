"""API tests in AWS mode, against moto's fake S3, DynamoDB and SNS."""

from __future__ import annotations

import base64
import json
import time
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from workers.upload_processor import handler as worker_handler

from .conftest import (
    BUCKET,
    PDF_BYTES,
    REGION,
    TABLE,
    aws_settings,
    create_topic_with_queue,
    published_messages,
    s3_created_event,
)

ALICE = {"X-Dev-User": "alice"}


def _create(client: TestClient, size: int = len(PDF_BYTES)) -> dict:
    resp = client.post(
        "/api/files",
        json={"filename": "report.pdf", "content_type": "application/pdf", "size": size},
        headers=ALICE,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _browser_upload(file_id: str, data: bytes = PDF_BYTES) -> None:
    """What the browser does with the presigned POST, done directly against moto."""
    boto3.client("s3", region_name=REGION).put_object(
        Bucket=BUCKET, Key=f"uploads/alice/{file_id}", Body=data, ContentType="application/pdf"
    )


def _process(app, file_id: str) -> dict:
    return worker_handler(s3_created_event(f"uploads/alice/{file_id}"), services=app.state.services)


@pytest.mark.usefixtures("aws")
def test_presigned_post_has_correct_conditions() -> None:
    with TestClient(create_app(aws_settings())) as client:
        body = _create(client, size=1234)

    upload = body["upload"]
    assert upload["target"] == "s3"
    assert upload["method"] == "POST"
    assert BUCKET in upload["url"]
    fields = upload["fields"]
    assert fields["key"] == f"uploads/alice/{body['file_id']}"
    assert fields["Content-Type"] == "application/pdf"
    assert "x-amz-signature" in fields

    policy = json.loads(base64.b64decode(fields["policy"]))
    conditions = policy["conditions"]
    assert {"Content-Type": "application/pdf"} in conditions
    assert ["content-length-range", 1, 1234] in conditions
    assert {"bucket": BUCKET} in conditions
    assert {"key": fields["key"]} in conditions


@pytest.mark.usefixtures("aws")
def test_dynamo_items_and_keys() -> None:
    app = create_app(aws_settings())
    with TestClient(app) as client:
        file_id = _create(client)["file_id"]
        _browser_upload(file_id)
        assert _process(app, file_id)["status"] == "ready"
        share = client.post(
            f"/api/files/{file_id}/share", json={"ttl_hours": 3}, headers=ALICE
        ).json()

    table = boto3.resource("dynamodb", region_name=REGION).Table(TABLE)
    file_item = table.get_item(Key={"PK": "USER#alice", "SK": f"FILE#{file_id}"})["Item"]
    assert file_item["entity"] == "file"
    assert file_item["status"] == "ready"
    assert file_item["filename"] == "report.pdf"
    assert int(file_item["size"]) == len(PDF_BYTES)

    share_item = table.get_item(Key={"PK": f"SHARE#{share['token']}", "SK": "META"})["Item"]
    assert share_item["file_id"] == file_id
    assert share_item["owner_id"] == "alice"
    expires_at = int(share_item["expires_at"])  # epoch seconds, for DynamoDB TTL
    assert abs(expires_at - (time.time() + 3 * 3600)) < 10

    ref = table.get_item(Key={"PK": "USER#alice", "SK": f"SHARE#{file_id}#{share['token']}"})[
        "Item"
    ]
    assert int(ref["expires_at"]) == expires_at

    tags = boto3.client("s3", region_name=REGION).get_object_tagging(
        Bucket=BUCKET, Key=f"uploads/alice/{file_id}"
    )["TagSet"]
    assert tags == [{"Key": "status", "Value": "ready"}]


@pytest.mark.usefixtures("aws")
def test_local_upload_route_is_disabled_in_aws_mode() -> None:
    with TestClient(create_app(aws_settings())) as client:
        file_id = _create(client)["file_id"]
        resp = client.post(
            f"/api/files/{file_id}/content",
            files={"file": ("r.pdf", PDF_BYTES, "application/pdf")},
            headers=ALICE,
        )
    assert resp.status_code == 404


@pytest.mark.usefixtures("aws")
def test_download_redirects_to_presigned_get_and_notifies_sns() -> None:
    topic_arn, queue_url = create_topic_with_queue()
    app = create_app(aws_settings(sns_topic_arn=topic_arn))
    with TestClient(app) as client:
        file_id = _create(client)["file_id"]
        _browser_upload(file_id)
        _process(app, file_id)
        token = client.post(f"/api/files/{file_id}/share", headers=ALICE).json()["token"]

        resp = client.get(f"/api/s/{token}", follow_redirects=False)
        assert resp.status_code == 302
        location = urlparse(resp.headers["location"])
        query = parse_qs(location.query)
        assert BUCKET in location.netloc + location.path
        assert location.path.endswith(f"uploads/alice/{file_id}")
        assert "X-Amz-Signature" in query
        assert query["response-content-disposition"][0].startswith("attachment;")

        files = client.get("/api/files", headers=ALICE).json()["files"]
        assert files[0]["download_count"] == 1

    messages = published_messages(queue_url)
    assert len(messages) == 1
    assert messages[0]["Subject"] == "CloudVault: report.pdf was downloaded"
    # SNS filter policies route the email to the owner by this attribute.
    assert messages[0]["MessageAttributes"]["owner_id"] == {"Type": "String", "Value": "alice"}
    # The owner gets a friendly plain-text email, not JSON, and never the link itself.
    body = messages[0]["Message"]
    assert 'downloaded your file "report.pdf"' in body
    assert "1 time in total" in body
    assert "Link expires:" in body
    assert "UTC" in body
    assert token not in body
    assert "/api/s/" not in body
    assert not body.lstrip().startswith("{")


@pytest.mark.usefixtures("aws")
def test_share_expiry_is_checked_in_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """DynamoDB TTL is not instant: an expired item may still exist, so the API checks too."""
    app = create_app(aws_settings())
    with TestClient(app) as client:
        file_id = _create(client)["file_id"]
        _browser_upload(file_id)
        _process(app, file_id)
        token = client.post(
            f"/api/files/{file_id}/share", json={"ttl_hours": 1}, headers=ALICE
        ).json()["token"]

        real_time = time.time
        monkeypatch.setattr(time, "time", lambda: real_time() + 3601)
        assert client.get(f"/api/s/{token}", follow_redirects=False).status_code == 410
        assert (
            client.get("/api/s/unknown-token-0000000000", follow_redirects=False).status_code == 404
        )


@pytest.mark.usefixtures("aws")
def test_sns_failure_does_not_block_download(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(aws_settings(sns_topic_arn="arn:aws:sns:ap-south-1:123456789012:missing"))
    with TestClient(app) as client:
        file_id = _create(client)["file_id"]
        _browser_upload(file_id)
        _process(app, file_id)
        token = client.post(f"/api/files/{file_id}/share", headers=ALICE).json()["token"]
        assert client.get(f"/api/s/{token}", follow_redirects=False).status_code == 302


@pytest.mark.usefixtures("aws")
def test_delete_removes_object_file_item_and_share_items() -> None:
    app = create_app(aws_settings())
    with TestClient(app) as client:
        file_id = _create(client)["file_id"]
        _browser_upload(file_id)
        _process(app, file_id)
        tokens = [
            client.post(f"/api/files/{file_id}/share", headers=ALICE).json()["token"]
            for _ in range(2)
        ]
        other = _create(client)["file_id"]

        assert client.delete(f"/api/files/{file_id}", headers=ALICE).status_code == 204
        assert [f["id"] for f in client.get("/api/files", headers=ALICE).json()["files"]] == [other]

    table = boto3.resource("dynamodb", region_name=REGION).Table(TABLE)
    items = table.scan()["Items"]
    assert all(file_id not in json.dumps(item, default=str) for item in items)
    assert all(f"SHARE#{t}" not in {i["PK"] for i in items} for t in tokens)
    s3 = boto3.client("s3", region_name=REGION)
    assert s3.list_objects_v2(Bucket=BUCKET).get("KeyCount", 0) == 0


@pytest.mark.usefixtures("aws")
def test_list_files_paginates() -> None:
    app = create_app(aws_settings())
    store = app.state.services.metadata
    real_query = store.table.query
    calls = []

    def small_pages(**kwargs):
        calls.append(kwargs)
        return real_query(Limit=2, **kwargs)

    with TestClient(app) as client:
        ids = {_create(client)["file_id"] for _ in range(5)}
        store.table.query = small_pages
        listed = {f["id"] for f in client.get("/api/files", headers=ALICE).json()["files"]}
    assert listed == ids
    assert len(calls) >= 3
