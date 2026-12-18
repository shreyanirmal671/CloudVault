"""Security auto-remediation: Lambda handler for CloudTrail events delivered by EventBridge.

- PutBucketAcl / PutBucketPolicy / DeletePublicAccessBlock -> turn S3 Block Public
  Access back on for that bucket.
- AuthorizeSecurityGroupIngress opening port 22 or 3389 to 0.0.0.0/0 or ::/0 ->
  revoke exactly that rule.
- ConsoleLogin by the root user -> alert.

Every action is logged and, when SNS_TOPIC_ARN is set, published to SNS.
The handler is idempotent: re-running it, or running it after the resource was
deleted, does nothing harmful.

Image CMD: security.remediation.handler
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.logging_config import configure_logging
from app.notify import Notifier, build_notifier

configure_logging()
log = logging.getLogger("cloudvault.remediation")

BUCKET_EVENTS = {"PutBucketAcl", "PutBucketPolicy", "DeletePublicAccessBlock"}
RISKY_PORTS = (22, 3389)
OPEN_IPV4 = "0.0.0.0/0"
OPEN_IPV6 = "::/0"
MISSING_BUCKET_CODES = {"NoSuchBucket", "404", "NotFound"}
MISSING_RULE_CODES = {
    "InvalidGroup.NotFound",
    "InvalidPermission.NotFound",
    "InvalidGroupId.Malformed",
}


@dataclass
class Clients:
    s3: Any
    ec2: Any
    notifier: Notifier


def default_clients() -> Clients:
    region = os.environ.get("AWS_REGION", "ap-south-1")
    return Clients(
        s3=boto3.client("s3", region_name=region),
        ec2=boto3.client("ec2", region_name=region),
        notifier=build_notifier(os.environ.get("SNS_TOPIC_ARN") or None, region),
    )


@dataclass
class Result:
    action: str
    status: str  # remediated | alerted | skipped | ignored
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"action": self.action, "status": self.status, **self.details}


def handler(event: dict[str, Any], context: Any = None, *, clients: Clients | None = None):
    clients = clients or default_clients()
    detail = event.get("detail") or {}
    name = detail.get("eventName", "")

    if detail.get("errorCode"):
        # The API call itself failed, so nothing changed.
        result = Result(name or "unknown", "ignored", {"reason": "API call failed"})
    elif name in BUCKET_EVENTS:
        result = block_public_bucket(clients, detail)
    elif name == "AuthorizeSecurityGroupIngress":
        result = revoke_open_admin_ports(clients, detail)
    elif name == "ConsoleLogin" and (detail.get("userIdentity") or {}).get("type") == "Root":
        result = Result("root_login_alert", "alerted", _actor(detail))
    else:
        result = Result(name or "unknown", "ignored", {"reason": "not a watched event"})

    log.info("remediation result", extra={"result": result.as_dict()})
    if result.status in {"remediated", "alerted"}:
        clients.notifier.publish(
            f"CloudVault security: {result.action} ({result.status})",
            {**result.as_dict(), "event_name": name, "event_time": detail.get("eventTime")},
        )
    return result.as_dict()


def _actor(detail: dict[str, Any]) -> dict[str, Any]:
    identity = detail.get("userIdentity") or {}
    return {
        "actor_arn": identity.get("arn"),
        "source_ip": detail.get("sourceIPAddress"),
        "region": detail.get("awsRegion"),
        "login_result": (detail.get("responseElements") or {}).get("ConsoleLogin"),
    }


def block_public_bucket(clients: Clients, detail: dict[str, Any]) -> Result:
    bucket = (detail.get("requestParameters") or {}).get("bucketName")
    if not bucket:
        return Result("block_public_access", "skipped", {"reason": "no bucket in event"})
    try:
        clients.s3.put_public_access_block(
            Bucket=bucket,
            PublicAccessBlockConfiguration={
                "BlockPublicAcls": True,
                "IgnorePublicAcls": True,
                "BlockPublicPolicy": True,
                "RestrictPublicBuckets": True,
            },
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in MISSING_BUCKET_CODES:
            return Result(
                "block_public_access", "skipped", {"bucket": bucket, "reason": "bucket not found"}
            )
        raise
    return Result("block_public_access", "remediated", {"bucket": bucket, **_actor(detail)})


def _items(container: Any) -> list[dict[str, Any]]:
    """CloudTrail wraps lists as {"items": [...]}."""
    if isinstance(container, dict):
        return list(container.get("items") or [])
    return list(container or [])


def _covers_risky_port(protocol: str, from_port: Any, to_port: Any) -> bool:
    if protocol == "-1":  # all traffic
        return True
    if protocol not in {"tcp", "6"}:
        return False
    if from_port is None or to_port is None:
        return False
    return any(int(from_port) <= port <= int(to_port) for port in RISKY_PORTS)


def find_open_admin_rules(request: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the exact IpPermissions to revoke (only the world-open ranges)."""
    to_revoke = []
    for perm in _items(request.get("ipPermissions")):
        protocol = str(perm.get("ipProtocol", ""))
        from_port, to_port = perm.get("fromPort"), perm.get("toPort")
        if not _covers_risky_port(protocol, from_port, to_port):
            continue
        v4 = [r for r in _items(perm.get("ipRanges")) if r.get("cidrIp") == OPEN_IPV4]
        v6 = [r for r in _items(perm.get("ipv6Ranges")) if r.get("cidrIpv6") == OPEN_IPV6]
        if not v4 and not v6:
            continue
        rule: dict[str, Any] = {"IpProtocol": protocol}
        if protocol != "-1":
            rule["FromPort"] = int(from_port)
            rule["ToPort"] = int(to_port)
        if v4:
            rule["IpRanges"] = [{"CidrIp": OPEN_IPV4}]
        if v6:
            rule["Ipv6Ranges"] = [{"CidrIpv6": OPEN_IPV6}]
        to_revoke.append(rule)
    return to_revoke


def revoke_open_admin_ports(clients: Clients, detail: dict[str, Any]) -> Result:
    request = detail.get("requestParameters") or {}
    group_id = request.get("groupId")
    rules = find_open_admin_rules(request)
    if not group_id or not rules:
        return Result("revoke_open_port", "ignored", {"reason": "no world-open 22/3389 rule"})

    revoked = []
    for rule in rules:
        try:
            clients.ec2.revoke_security_group_ingress(GroupId=group_id, IpPermissions=[rule])
            revoked.append(rule)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") not in MISSING_RULE_CODES:
                raise
            log.info("rule or group already gone", extra={"group_id": group_id})
    if not revoked:
        return Result(
            "revoke_open_port", "skipped", {"group_id": group_id, "reason": "already removed"}
        )
    return Result(
        "revoke_open_port",
        "remediated",
        {"group_id": group_id, "revoked": revoked, **_actor(detail)},
    )
