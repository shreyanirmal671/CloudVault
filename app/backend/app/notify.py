"""Notifications: log locally, publish to SNS on AWS."""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import Any, Literal

import boto3

log = logging.getLogger(__name__)

SubscriptionStatus = Literal["active", "pending_confirmation", "unavailable"]


class Notifier(ABC):
    @abstractmethod
    def publish(
        self,
        subject: str,
        message: dict[str, Any],
        *,
        owner_id: str | None = None,
        text: str | None = None,
    ) -> None:
        """Send a notification.

        owner_id: who it is for; SNS filter policies deliver it only to that owner.
        text: a plain-text body to send instead of the JSON message.
        """

    def ensure_owner_subscribed(self, owner_id: str) -> SubscriptionStatus:
        """Make sure the owner's email gets their notifications. Off unless overridden."""
        return "unavailable"


class LogNotifier(Notifier):
    def publish(
        self,
        subject: str,
        message: dict[str, Any],
        *,
        owner_id: str | None = None,
        text: str | None = None,
    ) -> None:
        log.info("notification: %s", subject, extra={"notification": message})


class SnsNotifier(Notifier):
    def __init__(
        self,
        topic_arn: str,
        region: str,
        *,
        user_pool_id: str = "",
        client: Any = None,
        cognito_client: Any = None,
    ) -> None:
        self.topic_arn = topic_arn
        self.region = region
        self.user_pool_id = user_pool_id
        self.sns = client or boto3.client("sns", region_name=region)
        self._cognito = cognito_client

    @property
    def cognito(self) -> Any:
        # Created on first use: the security Lambda never needs Cognito.
        if self._cognito is None:
            self._cognito = boto3.client("cognito-idp", region_name=self.region)
        return self._cognito

    def publish(
        self,
        subject: str,
        message: dict[str, Any],
        *,
        owner_id: str | None = None,
        text: str | None = None,
    ) -> None:
        request: dict[str, Any] = {
            "TopicArn": self.topic_arn,
            "Subject": subject[:100],  # SNS limit
            "Message": text if text else json.dumps(message, indent=2, default=str),
        }
        if owner_id:
            request["MessageAttributes"] = {
                "owner_id": {"DataType": "String", "StringValue": owner_id}
            }
        self.sns.publish(**request)
        log.info("published to SNS: %s", subject)

    def ensure_owner_subscribed(self, owner_id: str) -> SubscriptionStatus:
        """Subscribe the owner's verified Cognito email, filtered to their own messages."""
        if not self.user_pool_id:
            return "unavailable"

        email = self._verified_email(owner_id)
        if email is None:
            return "unavailable"

        existing = self._subscription_arn(email)
        if existing is not None:
            return "pending_confirmation" if existing == "PendingConfirmation" else "active"

        self.sns.subscribe(
            TopicArn=self.topic_arn,
            Protocol="email",
            Endpoint=email,
            Attributes={
                "FilterPolicy": json.dumps({"owner_id": [owner_id]}),
                "FilterPolicyScope": "MessageAttributes",
            },
        )
        log.info("subscribed owner to download notifications")
        return "pending_confirmation"

    def _verified_email(self, owner_id: str) -> str | None:
        if '"' in owner_id or "\\" in owner_id:  # never break out of the filter string
            return None
        users = self.cognito.list_users(
            UserPoolId=self.user_pool_id,
            Filter=f'sub = "{owner_id}"',
            Limit=1,
        ).get("Users", [])
        if not users:
            return None
        attributes = {a["Name"]: a.get("Value", "") for a in users[0].get("Attributes", [])}
        email = attributes.get("email")
        if not email or attributes.get("email_verified") != "true":
            return None
        return email

    def _subscription_arn(self, email: str) -> str | None:
        """The topic's email subscription for this address, if any."""
        wanted = email.lower()
        request: dict[str, Any] = {"TopicArn": self.topic_arn}
        while True:
            page = self.sns.list_subscriptions_by_topic(**request)
            for sub in page.get("Subscriptions", []):
                if sub.get("Protocol") == "email" and sub.get("Endpoint", "").lower() == wanted:
                    return sub["SubscriptionArn"]
            if not page.get("NextToken"):
                return None
            request["NextToken"] = page["NextToken"]


def build_notifier(topic_arn: str | None, region: str, user_pool_id: str = "") -> Notifier:
    if not topic_arn:
        return LogNotifier()
    return SnsNotifier(topic_arn, region, user_pool_id=user_pool_id)
