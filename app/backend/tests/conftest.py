"""Shared test fixtures. No test may touch real AWS or the network."""

from __future__ import annotations

import io
import json
import socket
from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app.config import Settings
from app.main import create_app

REGION = "ap-south-1"
BUCKET = "cloudvault-test-files"
TABLE = "cloudvault-test"

PDF_BYTES = b"%PDF-1.7\n" + b"0" * 200 + b"\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _no_real_aws_or_network(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": REGION,
        "AWS_REGION": REGION,
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)

    real_connect = socket.socket.connect

    def guarded_connect(self: socket.socket, address: object) -> object:
        # Unix sockets and loopback stay allowed: asyncio uses a loopback socket pair on Windows.
        if self.family == getattr(socket, "AF_UNIX", None) or (
            isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}
        ):
            return real_connect(self, address)
        raise RuntimeError(f"Tests must not use the network (tried to connect to {address})")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


def local_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "storage_backend": "local",
        "auth_mode": "dev",
        "local_data_dir": tmp_path / "data",
        "sns_topic_arn": None,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def aws_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "storage_backend": "aws",
        "auth_mode": "dev",
        "aws_region": REGION,
        "s3_bucket": BUCKET,
        "dynamodb_table": TABLE,
        "sns_topic_arn": None,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(local_settings(tmp_path))) as test_client:
        yield test_client


def create_and_upload(
    client: TestClient,
    *,
    user: str = "alice",
    filename: str = "report.pdf",
    content_type: str = "application/pdf",
    data: bytes = PDF_BYTES,
) -> dict:
    """Run the local upload flow. Returns the file as listed by the API."""
    headers = {"X-Dev-User": user}
    resp = client.post(
        "/api/files",
        json={"filename": filename, "content_type": content_type, "size": len(data)},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    upload = resp.json()["upload"]
    assert upload["target"] == "api"
    resp = client.post(
        upload["url"],
        data=upload["fields"],
        files={"file": (filename, io.BytesIO(data), content_type)},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---- AWS (moto) helpers ---------------------------------------------------------


def create_aws_resources() -> None:
    """Bucket and table shaped like the ones Terraform will create."""
    s3 = boto3.client("s3", region_name=REGION)
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
    dynamodb = boto3.client("dynamodb", region_name=REGION)
    dynamodb.create_table(
        TableName=TABLE,
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.update_time_to_live(
        TableName=TABLE,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": "expires_at"},
    )


def create_topic_with_queue() -> tuple[str, str]:
    """An SNS topic with an SQS subscriber, so tests can read what was published."""
    sns = boto3.client("sns", region_name=REGION)
    sqs = boto3.client("sqs", region_name=REGION)
    topic_arn = sns.create_topic(Name="cloudvault-alerts")["TopicArn"]
    queue_url = sqs.create_queue(QueueName="alerts-inbox")["QueueUrl"]
    queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])[
        "Attributes"
    ]["QueueArn"]
    sns.subscribe(TopicArn=topic_arn, Protocol="sqs", Endpoint=queue_arn)
    return topic_arn, queue_url


def published_messages(queue_url: str) -> list[dict]:
    sqs = boto3.client("sqs", region_name=REGION)
    messages = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10).get("Messages", [])
    return [json.loads(m["Body"]) for m in messages]


@pytest.fixture
def aws() -> Iterator[None]:
    with mock_aws():
        create_aws_resources()
        yield


def s3_created_event(key: str, bucket: str = BUCKET) -> dict:
    return {
        "version": "0",
        "id": "test-event",
        "detail-type": "Object Created",
        "source": "aws.s3",
        "region": REGION,
        "detail": {"bucket": {"name": bucket}, "object": {"key": key, "size": 1}},
    }
