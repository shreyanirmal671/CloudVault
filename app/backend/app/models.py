"""Request and response bodies of the API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .config import MAX_LINK_TTL_HOURS
from .storage import FileRecord


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class CreateFileRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255, examples=["report.pdf"])
    content_type: str = Field(min_length=1, max_length=255, examples=["application/pdf"])
    size: int = Field(gt=0, description="File size in bytes", examples=[48213])


class UploadInstructions(BaseModel):
    url: str
    method: Literal["POST"] = "POST"
    fields: dict[str, str] = Field(
        default_factory=dict,
        description="Form fields to send before the file (multipart/form-data, file field 'file')",
    )
    target: Literal["api", "s3"] = Field(
        description="'api': send the request to this API with your auth header. "
        "'s3': send it to S3 without any auth header."
    )


class CreateFileResponse(BaseModel):
    file_id: str
    upload: UploadInstructions


class FileOut(BaseModel):
    id: str
    name: str
    size: int
    content_type: str
    status: Literal["pending", "ready", "rejected"]
    created_at: datetime
    download_count: int = 0
    reject_reason: str | None = None

    @classmethod
    def from_record(cls, record: FileRecord) -> FileOut:
        return cls(
            id=record.file_id,
            name=record.filename,
            size=record.size,
            content_type=record.content_type,
            status=record.status,
            created_at=datetime.fromisoformat(record.created_at),
            download_count=record.download_count,
            reject_reason=record.reject_reason,
        )


class FileListResponse(BaseModel):
    files: list[FileOut]


class ShareRequest(BaseModel):
    ttl_hours: int | None = Field(default=None, ge=1, le=MAX_LINK_TTL_HOURS)


class ShareResponse(BaseModel):
    token: str
    url: str
    expires_at: datetime
    # Download emails to the owner: active, pending_confirmation (they must click the
    # link in the AWS confirmation email first) or unavailable.
    notifications: Literal["active", "pending_confirmation", "unavailable"] = "unavailable"


class ErrorResponse(BaseModel):
    detail: str
