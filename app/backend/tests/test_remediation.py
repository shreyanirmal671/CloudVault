"""Security auto-remediation tests (moto S3, EC2, SNS)."""

from __future__ import annotations

import json
from typing import Any

import boto3
import pytest
from moto import mock_aws

from app.notify import Notifier, SnsNotifier
from security import remediation
from security.remediation import Clients

from .conftest import REGION, create_topic_with_queue, published_messages


class RecordingNotifier(Notifier):
    def __init__(self) -> None:
        self.messages: list[tuple[str, dict[str, Any]]] = []

    def publish(
        self,
        subject: str,
        message: dict[str, Any],
        *,
        owner_id: str | None = None,
        text: str | None = None,
    ) -> None:
        self.messages.append((subject, message))


@pytest.fixture
def clients():
    with mock_aws():
        yield Clients(
            s3=boto3.client("s3", region_name=REGION),
            ec2=boto3.client("ec2", region_name=REGION),
            notifier=RecordingNotifier(),
        )


def cloudtrail(event_name: str, request: dict | None = None, **extra: Any) -> dict:
    detail = {
        "eventName": event_name,
        "eventTime": "2026-12-18T10:00:00Z",
        "awsRegion": REGION,
        "sourceIPAddress": "203.0.113.10",
        "userIdentity": {"type": "IAMUser", "arn": "arn:aws:iam::123456789012:user/dev"},
        "requestParameters": request or {},
        **extra,
    }
    return {"detail-type": "AWS API Call via CloudTrail", "source": "aws.s3", "detail": detail}


def _bucket(clients: Clients, name: str = "leaky-bucket") -> str:
    clients.s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": REGION})
    return name


@pytest.mark.parametrize(
    "event_name", ["PutBucketAcl", "PutBucketPolicy", "DeletePublicAccessBlock"]
)
def test_public_bucket_is_blocked_again(clients: Clients, event_name: str) -> None:
    bucket = _bucket(clients)
    result = remediation.handler(cloudtrail(event_name, {"bucketName": bucket}), clients=clients)

    assert result["status"] == "remediated"
    config = clients.s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
    assert config == {
        "BlockPublicAcls": True,
        "IgnorePublicAcls": True,
        "BlockPublicPolicy": True,
        "RestrictPublicBuckets": True,
    }
    assert len(clients.notifier.messages) == 1
    subject, message = clients.notifier.messages[0]
    assert "block_public_access" in subject
    assert message["bucket"] == bucket
    assert message["actor_arn"].endswith("user/dev")


def test_missing_bucket_does_not_crash(clients: Clients) -> None:
    result = remediation.handler(
        cloudtrail("PutBucketPolicy", {"bucketName": "bucket-that-is-gone"}), clients=clients
    )
    assert result["status"] == "skipped"
    assert clients.notifier.messages == []


def test_bucket_event_without_bucket_name_is_skipped(clients: Clients) -> None:
    assert remediation.handler(cloudtrail("PutBucketAcl"), clients=clients)["status"] == "skipped"


def _security_group(clients: Clients) -> str:
    vpc_id = clients.ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    return clients.ec2.create_security_group(GroupName="web", Description="test", VpcId=vpc_id)[
        "GroupId"
    ]


def _ingress(group_id: str) -> set[tuple]:
    import boto3 as b3

    group = b3.client("ec2", region_name=REGION).describe_security_groups(GroupIds=[group_id])
    rules = set()
    for perm in group["SecurityGroups"][0]["IpPermissions"]:
        for r in perm.get("IpRanges", []):
            rules.add((perm.get("FromPort"), r["CidrIp"]))
        for r in perm.get("Ipv6Ranges", []):
            rules.add((perm.get("FromPort"), r["CidrIpv6"]))
    return rules


def _authorize_event(
    group_id: str, port: int, cidrs: list[str], v6: list[str] | None = None
) -> dict:
    perm: dict[str, Any] = {
        "ipProtocol": "tcp",
        "fromPort": port,
        "toPort": port,
        "ipRanges": {"items": [{"cidrIp": c} for c in cidrs]},
    }
    if v6:
        perm["ipv6Ranges"] = {"items": [{"cidrIpv6": c} for c in v6]}
    return cloudtrail(
        "AuthorizeSecurityGroupIngress", {"groupId": group_id, "ipPermissions": {"items": [perm]}}
    )


def test_open_ssh_rule_is_revoked_exactly(clients: Clients) -> None:
    group_id = _security_group(clients)
    clients.ec2.authorize_security_group_ingress(
        GroupId=group_id,
        IpPermissions=[
            {
                "IpProtocol": "tcp",
                "FromPort": 22,
                "ToPort": 22,
                "IpRanges": [{"CidrIp": "0.0.0.0/0"}, {"CidrIp": "10.0.0.0/8"}],
            },
            {
                "IpProtocol": "tcp",
                "FromPort": 443,
                "ToPort": 443,
                "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
            },
        ],
    )

    event = _authorize_event(group_id, 22, ["0.0.0.0/0", "10.0.0.0/8"])
    result = remediation.handler(event, clients=clients)

    assert result["status"] == "remediated"
    assert result["revoked"] == [
        {"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}
    ]
    # Only the world-open SSH rule is gone; the private SSH rule and HTTPS stay.
    assert _ingress(group_id) == {(22, "10.0.0.0/8"), (443, "0.0.0.0/0")}
    assert len(clients.notifier.messages) == 1

    # Running again is harmless.
    again = remediation.handler(event, clients=clients)
    assert again["status"] in {"skipped", "remediated"}
    assert _ingress(group_id) == {(22, "10.0.0.0/8"), (443, "0.0.0.0/0")}


def test_open_rdp_ipv6_rule_is_revoked(clients: Clients) -> None:
    group_id = _security_group(clients)
    clients.ec2.authorize_security_group_ingress(
        GroupId=group_id,
        IpPermissions=[
            {
                "IpProtocol": "tcp",
                "FromPort": 3389,
                "ToPort": 3389,
                "Ipv6Ranges": [{"CidrIpv6": "::/0"}],
            }
        ],
    )
    result = remediation.handler(_authorize_event(group_id, 3389, [], v6=["::/0"]), clients=clients)
    assert result["status"] == "remediated"
    assert _ingress(group_id) == set()


def test_safe_ingress_rules_are_left_alone(clients: Clients) -> None:
    group_id = _security_group(clients)
    for event in (
        _authorize_event(group_id, 443, ["0.0.0.0/0"]),
        _authorize_event(group_id, 22, ["10.0.0.0/8"]),
    ):
        assert remediation.handler(event, clients=clients)["status"] == "ignored"
    assert clients.notifier.messages == []


def test_missing_security_group_does_not_crash(clients: Clients) -> None:
    result = remediation.handler(
        _authorize_event("sg-0123456789abcdef0", 22, ["0.0.0.0/0"]), clients=clients
    )
    assert result["status"] == "skipped"


@pytest.mark.parametrize(
    ("perm", "expected"),
    [
        (
            {"ipProtocol": "-1", "ipRanges": {"items": [{"cidrIp": "0.0.0.0/0"}]}},
            [{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}],
        ),
        (
            {
                "ipProtocol": "tcp",
                "fromPort": 0,
                "toPort": 65535,
                "ipRanges": {"items": [{"cidrIp": "0.0.0.0/0"}]},
            },
            [
                {
                    "IpProtocol": "tcp",
                    "FromPort": 0,
                    "ToPort": 65535,
                    "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
                }
            ],
        ),
        (
            {
                "ipProtocol": "udp",
                "fromPort": 22,
                "toPort": 22,
                "ipRanges": {"items": [{"cidrIp": "0.0.0.0/0"}]},
            },
            [],
        ),
        ({"ipProtocol": "tcp", "ipRanges": {"items": [{"cidrIp": "0.0.0.0/0"}]}}, []),
    ],
)
def test_find_open_admin_rules(perm: dict, expected: list) -> None:
    assert remediation.find_open_admin_rules({"ipPermissions": {"items": [perm]}}) == expected


def test_root_login_publishes_to_sns() -> None:
    with mock_aws():
        topic_arn, queue_url = create_topic_with_queue()
        clients = Clients(
            s3=boto3.client("s3", region_name=REGION),
            ec2=boto3.client("ec2", region_name=REGION),
            notifier=SnsNotifier(topic_arn, REGION),
        )
        event = cloudtrail(
            "ConsoleLogin",
            userIdentity={"type": "Root", "arn": "arn:aws:iam::123456789012:root"},
            responseElements={"ConsoleLogin": "Success"},
        )
        result = remediation.handler(event, clients=clients)
        messages = published_messages(queue_url)

    assert result["status"] == "alerted"
    assert len(messages) == 1
    assert "root_login_alert" in messages[0]["Subject"]
    body = json.loads(messages[0]["Message"])
    assert body["actor_arn"].endswith(":root")
    assert body["login_result"] == "Success"


def test_non_root_login_and_other_events_are_ignored(clients: Clients) -> None:
    assert remediation.handler(cloudtrail("ConsoleLogin"), clients=clients)["status"] == "ignored"
    assert remediation.handler(cloudtrail("RunInstances"), clients=clients)["status"] == "ignored"
    assert remediation.handler({}, clients=clients)["status"] == "ignored"
    assert clients.notifier.messages == []


def test_failed_api_calls_are_ignored(clients: Clients) -> None:
    event = cloudtrail("PutBucketPolicy", {"bucketName": "x"}, errorCode="AccessDenied")
    assert remediation.handler(event, clients=clients)["status"] == "ignored"


def test_default_clients_use_environment(monkeypatch) -> None:
    monkeypatch.setenv("SNS_TOPIC_ARN", "arn:aws:sns:ap-south-1:123456789012:alerts")
    with mock_aws():
        clients = remediation.default_clients()
    assert isinstance(clients.notifier, SnsNotifier)
