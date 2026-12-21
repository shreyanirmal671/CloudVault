"""Per-owner download emails: SnsNotifier.ensure_owner_subscribed and the share route."""

from __future__ import annotations

import json
from pathlib import Path

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app.main import create_app
from app.notify import LogNotifier, SnsNotifier, build_notifier

from .conftest import REGION, create_and_upload, local_settings

EMAIL = "owner@example.com"


@pytest.fixture
def sns_and_cognito():
    with mock_aws():
        yield


def _topic() -> str:
    return boto3.client("sns", region_name=REGION).create_topic(Name="downloads")["TopicArn"]


def _user_pool_with(email: str, *, verified: bool = True) -> tuple[str, str]:
    """A moto user pool with one user. Returns (pool id, the user's sub)."""
    cognito = boto3.client("cognito-idp", region_name=REGION)
    pool_id = cognito.create_user_pool(PoolName="cloudvault-test")["UserPool"]["Id"]
    user = cognito.admin_create_user(
        UserPoolId=pool_id,
        Username=email,
        UserAttributes=[
            {"Name": "email", "Value": email},
            {"Name": "email_verified", "Value": "true" if verified else "false"},
        ],
    )["User"]
    sub = next(a["Value"] for a in user["Attributes"] if a["Name"] == "sub")
    return pool_id, sub


def _email_subscriptions(topic_arn: str) -> list[dict]:
    subs = boto3.client("sns", region_name=REGION).list_subscriptions_by_topic(TopicArn=topic_arn)[
        "Subscriptions"
    ]
    return [s for s in subs if s["Protocol"] == "email"]


@pytest.mark.usefixtures("sns_and_cognito")
def test_verified_user_is_subscribed_with_a_filter_policy() -> None:
    topic_arn = _topic()
    pool_id, sub = _user_pool_with(EMAIL)
    notifier = SnsNotifier(topic_arn, REGION, user_pool_id=pool_id)

    assert notifier.ensure_owner_subscribed(sub) == "pending_confirmation"

    subs = _email_subscriptions(topic_arn)
    assert len(subs) == 1
    assert subs[0]["Endpoint"] == EMAIL
    attributes = boto3.client("sns", region_name=REGION).get_subscription_attributes(
        SubscriptionArn=subs[0]["SubscriptionArn"]
    )["Attributes"]
    assert json.loads(attributes["FilterPolicy"]) == {"owner_id": [sub]}
    assert attributes["FilterPolicyScope"] == "MessageAttributes"


@pytest.mark.usefixtures("sns_and_cognito")
def test_subscribing_twice_does_not_create_a_second_subscription() -> None:
    topic_arn = _topic()
    pool_id, sub = _user_pool_with(EMAIL)
    notifier = SnsNotifier(topic_arn, REGION, user_pool_id=pool_id)

    notifier.ensure_owner_subscribed(sub)
    second = notifier.ensure_owner_subscribed(sub)

    assert second in {"active", "pending_confirmation"}
    assert len(_email_subscriptions(topic_arn)) == 1


@pytest.mark.usefixtures("sns_and_cognito")
def test_existing_subscription_is_matched_case_insensitively() -> None:
    topic_arn = _topic()
    pool_id, sub = _user_pool_with(EMAIL)
    boto3.client("sns", region_name=REGION).subscribe(
        TopicArn=topic_arn, Protocol="email", Endpoint="Owner@Example.COM"
    )
    notifier = SnsNotifier(topic_arn, REGION, user_pool_id=pool_id)

    assert notifier.ensure_owner_subscribed(sub) in {"active", "pending_confirmation"}
    assert len(_email_subscriptions(topic_arn)) == 1


@pytest.mark.usefixtures("sns_and_cognito")
def test_unverified_email_is_not_subscribed() -> None:
    topic_arn = _topic()
    pool_id, sub = _user_pool_with(EMAIL, verified=False)
    notifier = SnsNotifier(topic_arn, REGION, user_pool_id=pool_id)

    assert notifier.ensure_owner_subscribed(sub) == "unavailable"
    assert _email_subscriptions(topic_arn) == []


@pytest.mark.usefixtures("sns_and_cognito")
def test_unknown_user_is_not_subscribed() -> None:
    topic_arn = _topic()
    pool_id, _ = _user_pool_with(EMAIL)
    notifier = SnsNotifier(topic_arn, REGION, user_pool_id=pool_id)

    assert notifier.ensure_owner_subscribed("not-a-real-sub") == "unavailable"
    assert notifier.ensure_owner_subscribed('bad"sub') == "unavailable"
    assert _email_subscriptions(topic_arn) == []


@pytest.mark.usefixtures("sns_and_cognito")
def test_no_user_pool_means_unavailable() -> None:
    topic_arn = _topic()
    notifier = SnsNotifier(topic_arn, REGION)

    assert notifier.ensure_owner_subscribed("some-sub") == "unavailable"
    assert _email_subscriptions(topic_arn) == []
    assert LogNotifier().ensure_owner_subscribed("some-sub") == "unavailable"


class PagedSns:
    """Returns subscriptions over two pages, like SNS does past 100 subscriptions."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def list_subscriptions_by_topic(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        if "NextToken" not in kwargs:
            return {
                "Subscriptions": [{"Protocol": "email", "Endpoint": "someone@else.com"}],
                "NextToken": "page-2",
            }
        return {
            "Subscriptions": [
                {"Protocol": "email", "Endpoint": EMAIL, "SubscriptionArn": "PendingConfirmation"}
            ]
        }

    def subscribe(self, **kwargs) -> dict:
        raise AssertionError("must not subscribe again")


class VerifiedCognito:
    def list_users(self, **kwargs) -> dict:
        assert kwargs["Filter"] == 'sub = "owner-1"'
        assert kwargs["Limit"] == 1
        return {
            "Users": [
                {
                    "Attributes": [
                        {"Name": "email", "Value": EMAIL},
                        {"Name": "email_verified", "Value": "true"},
                    ]
                }
            ]
        }


def test_subscriptions_are_found_on_later_pages() -> None:
    sns = PagedSns()
    notifier = SnsNotifier(
        "arn:topic", REGION, user_pool_id="pool", client=sns, cognito_client=VerifiedCognito()
    )

    assert notifier.ensure_owner_subscribed("owner-1") == "pending_confirmation"
    assert sns.calls == [
        {"TopicArn": "arn:topic"},
        {"TopicArn": "arn:topic", "NextToken": "page-2"},
    ]


def test_build_notifier_passes_the_user_pool_through() -> None:
    with mock_aws():
        notifier = build_notifier("arn:aws:sns:ap-south-1:123456789012:t", REGION, "pool-1")
    assert isinstance(notifier, SnsNotifier)
    assert notifier.user_pool_id == "pool-1"
    assert isinstance(build_notifier(None, REGION, "pool-1"), LogNotifier)


# ---- The share route ------------------------------------------------------------------


def test_share_is_created_even_if_subscribing_fails(tmp_path: Path) -> None:
    app = create_app(local_settings(tmp_path))
    with TestClient(app) as client:
        uploaded = create_and_upload(client)

        def broken(owner_id: str) -> str:
            raise RuntimeError("Cognito is down")

        app.state.services.notifier.ensure_owner_subscribed = broken
        resp = client.post(f"/api/files/{uploaded['id']}/share", headers={"X-Dev-User": "alice"})

    assert resp.status_code == 201
    assert resp.json()["notifications"] == "unavailable"
    assert resp.json()["url"].endswith(resp.json()["token"])


def test_share_reports_the_subscription_status(tmp_path: Path) -> None:
    app = create_app(local_settings(tmp_path))
    with TestClient(app) as client:
        uploaded = create_and_upload(client)
        app.state.services.notifier.ensure_owner_subscribed = lambda owner_id: "active"
        resp = client.post(f"/api/files/{uploaded['id']}/share", headers={"X-Dev-User": "alice"})

    assert resp.status_code == 201
    assert resp.json()["notifications"] == "active"


def test_dev_auth_never_passes_a_user_pool(tmp_path: Path) -> None:
    settings = local_settings(
        tmp_path,
        sns_topic_arn="arn:aws:sns:ap-south-1:123456789012:t",
        cognito_user_pool_id="pool-1",
    )
    with mock_aws():
        notifier = create_app(settings).state.services.notifier
    assert isinstance(notifier, SnsNotifier)
    assert notifier.user_pool_id == ""
