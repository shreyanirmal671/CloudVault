"""Notifications: log locally, publish to SNS on AWS."""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import Any

import boto3

log = logging.getLogger(__name__)


class Notifier(ABC):
    @abstractmethod
    def publish(self, subject: str, message: dict[str, Any]) -> None: ...


class LogNotifier(Notifier):
    def publish(self, subject: str, message: dict[str, Any]) -> None:
        log.info("notification: %s", subject, extra={"notification": message})


class SnsNotifier(Notifier):
    def __init__(self, topic_arn: str, region: str, *, client: Any = None) -> None:
        self.topic_arn = topic_arn
        self.sns = client or boto3.client("sns", region_name=region)

    def publish(self, subject: str, message: dict[str, Any]) -> None:
        self.sns.publish(
            TopicArn=self.topic_arn,
            Subject=subject[:100],  # SNS limit
            Message=json.dumps(message, indent=2, default=str),
        )
        log.info("published to SNS: %s", subject)


def build_notifier(topic_arn: str | None, region: str) -> Notifier:
    return SnsNotifier(topic_arn, region) if topic_arn else LogNotifier()
