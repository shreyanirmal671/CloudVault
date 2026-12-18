"""Storage interfaces. The API, the worker and the tests only talk to these."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import BinaryIO, Literal

FileStatus = Literal["pending", "ready", "rejected"]

# Blob keys look like uploads/<user_id>/<file_id>. The original filename is never
# part of the key, so user input cannot influence object paths.
KEY_PATTERN = re.compile(r"^uploads/(?P<user_id>[A-Za-z0-9_.@-]{1,128})/(?P<file_id>[0-9a-f]{32})$")


def blob_key(user_id: str, file_id: str) -> str:
    key = f"uploads/{user_id}/{file_id}"
    if not KEY_PATTERN.match(key):
        raise ValueError("invalid user or file id")
    return key


def parse_blob_key(key: str) -> tuple[str, str] | None:
    match = KEY_PATTERN.match(key)
    if not match:
        return None
    return match["user_id"], match["file_id"]


@dataclass
class FileRecord:
    file_id: str
    owner_id: str
    filename: str
    content_type: str
    size: int
    status: FileStatus
    created_at: str  # ISO 8601, UTC
    download_count: int = 0
    reject_reason: str | None = None

    @property
    def key(self) -> str:
        return blob_key(self.owner_id, self.file_id)


@dataclass
class ShareLink:
    token: str
    file_id: str
    owner_id: str
    expires_at: int  # epoch seconds (DynamoDB TTL attribute)
    created_at: str
    download_count: int = 0


@dataclass
class BlobInfo:
    size: int
    content_type: str


@dataclass
class UploadTarget:
    url: str
    method: str
    fields: dict[str, str] = field(default_factory=dict)
    target: Literal["api", "s3"] = "api"


class BlobStore(ABC):
    """Where file bytes live (local disk or S3)."""

    @abstractmethod
    def create_upload_target(
        self, key: str, content_type: str, max_bytes: int, *, api_upload_url: str
    ) -> UploadTarget:
        """Return where the browser should send the file bytes."""

    @abstractmethod
    def open(self, key: str) -> BinaryIO:
        """Open the blob for reading. Raises FileNotFoundError if missing."""

    @abstractmethod
    def download_url(self, key: str, filename: str, content_type: str) -> str | None:
        """A direct, short-lived download URL, or None if the API must stream the bytes."""

    @abstractmethod
    def head(self, key: str) -> BlobInfo | None:
        """Size and content type, or None if the blob does not exist."""

    @abstractmethod
    def tag(self, key: str, status: FileStatus) -> None:
        """Record the processing status on the blob itself."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete the blob. Deleting a missing blob is not an error."""


class MetadataStore(ABC):
    """File records and share links (SQLite or DynamoDB)."""

    @abstractmethod
    def put_file(self, record: FileRecord) -> None: ...

    @abstractmethod
    def get_file(self, owner_id: str, file_id: str) -> FileRecord | None: ...

    @abstractmethod
    def list_files(self, owner_id: str) -> list[FileRecord]: ...

    @abstractmethod
    def update_file(
        self,
        owner_id: str,
        file_id: str,
        *,
        status: FileStatus,
        size: int | None = None,
        reject_reason: str | None = None,
    ) -> None: ...

    @abstractmethod
    def delete_file(self, owner_id: str, file_id: str) -> None:
        """Delete the file record and every share link that points to it."""

    @abstractmethod
    def put_share(self, link: ShareLink) -> None: ...

    @abstractmethod
    def get_share(self, token: str) -> ShareLink | None:
        """Return the link even if expired; callers must check expires_at."""

    @abstractmethod
    def record_download(self, link: ShareLink) -> None:
        """Increment the download counters of the link and its file."""
