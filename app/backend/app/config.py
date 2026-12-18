"""Application settings, read from environment variables (and an optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_CONTENT_TYPES = [
    "application/pdf",
    "image/png",
    "image/jpeg",
    "text/plain",
    "application/zip",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
]

MAX_LINK_TTL_HOURS = 168  # 7 days


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    storage_backend: Literal["local", "aws"] = "local"
    auth_mode: Literal["dev", "cognito"] = "dev"

    aws_region: str = "ap-south-1"
    s3_bucket: str = ""
    dynamodb_table: str = ""
    sns_topic_arn: str | None = None

    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""

    link_ttl_hours: int = Field(default=24, ge=1, le=MAX_LINK_TTL_HOURS)
    max_upload_mb: int = Field(default=25, ge=1, le=5120)
    allowed_content_types: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_CONTENT_TYPES)
    )

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"]
    )
    local_data_dir: Path = Path("./data")
    public_api_url: str = ""

    # How long presigned upload / download URLs stay valid.
    upload_url_ttl_seconds: int = 900
    download_url_ttl_seconds: int = 300

    @field_validator("allowed_content_types", "cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("allowed_content_types")
    @classmethod
    def _lower(cls, value: list[str]) -> list[str]:
        return [item.lower() for item in value]

    @field_validator("sns_topic_arn", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return value or None

    @model_validator(mode="after")
    def _check_required(self) -> Settings:
        missing = []
        if self.storage_backend == "aws":
            missing += [n for n in ("s3_bucket", "dynamodb_table") if not getattr(self, n)]
        if self.auth_mode == "cognito":
            missing += [
                n for n in ("cognito_user_pool_id", "cognito_app_client_id") if not getattr(self, n)
            ]
        if missing:
            names = ", ".join(n.upper() for n in missing)
            raise ValueError(f"Missing required settings: {names}")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
