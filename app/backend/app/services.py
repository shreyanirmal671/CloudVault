"""Builds the storage and notification backends chosen by the settings."""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .notify import Notifier, build_notifier
from .storage import BlobStore, MetadataStore


@dataclass
class Services:
    settings: Settings
    blobs: BlobStore
    metadata: MetadataStore
    notifier: Notifier


def build_services(settings: Settings) -> Services:
    if settings.storage_backend == "aws":
        from .storage.aws import DynamoMetadataStore, S3BlobStore

        blobs: BlobStore = S3BlobStore(
            settings.s3_bucket,
            settings.aws_region,
            upload_ttl=settings.upload_url_ttl_seconds,
            download_ttl=settings.download_url_ttl_seconds,
        )
        metadata: MetadataStore = DynamoMetadataStore(settings.dynamodb_table, settings.aws_region)
    else:
        from .storage.local import LocalBlobStore, LocalMetadataStore

        blobs = LocalBlobStore(settings.local_data_dir)
        metadata = LocalMetadataStore(settings.local_data_dir / "cloudvault.db")

    # Owners can only be subscribed by email when real Cognito users exist.
    user_pool_id = settings.cognito_user_pool_id if settings.auth_mode == "cognito" else ""
    return Services(
        settings=settings,
        blobs=blobs,
        metadata=metadata,
        notifier=build_notifier(settings.sns_topic_arn, settings.aws_region, user_pool_id),
    )
