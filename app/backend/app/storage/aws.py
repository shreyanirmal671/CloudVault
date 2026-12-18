"""AWS backends: S3 for blobs (presigned POST/GET) and DynamoDB (single table) for metadata."""

from __future__ import annotations

import logging
from typing import Any, BinaryIO, cast

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

from .base import (
    BlobInfo,
    BlobStore,
    FileRecord,
    FileStatus,
    MetadataStore,
    ShareLink,
    UploadTarget,
)
from .util import content_disposition

log = logging.getLogger(__name__)


class S3BlobStore(BlobStore):
    def __init__(
        self,
        bucket: str,
        region: str,
        *,
        upload_ttl: int = 900,
        download_ttl: int = 300,
        client: Any = None,
    ) -> None:
        self.bucket = bucket
        self.upload_ttl = upload_ttl
        self.download_ttl = download_ttl
        self.s3 = client or boto3.client(
            "s3",
            region_name=region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
        )

    def create_upload_target(
        self, key: str, content_type: str, max_bytes: int, *, api_upload_url: str
    ) -> UploadTarget:
        # The browser uploads straight to S3. The signed policy pins the key, the
        # content type and the allowed size, so the browser cannot change them.
        post = self.s3.generate_presigned_post(
            Bucket=self.bucket,
            Key=key,
            Fields={"Content-Type": content_type},
            Conditions=[
                {"Content-Type": content_type},
                ["content-length-range", 1, max_bytes],
            ],
            ExpiresIn=self.upload_ttl,
        )
        return UploadTarget(url=post["url"], method="POST", fields=post["fields"], target="s3")

    def open(self, key: str) -> BinaryIO:
        try:
            return cast(BinaryIO, self.s3.get_object(Bucket=self.bucket, Key=key)["Body"])
        except ClientError as exc:
            if _code(exc) in {"NoSuchKey", "404"}:
                raise FileNotFoundError(key) from exc
            raise

    def download_url(self, key: str, filename: str, content_type: str) -> str | None:
        return self.s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ResponseContentDisposition": content_disposition(filename),
                "ResponseContentType": content_type,
            },
            ExpiresIn=self.download_ttl,
        )

    def head(self, key: str) -> BlobInfo | None:
        try:
            resp = self.s3.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if _code(exc) in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise
        return BlobInfo(
            size=int(resp["ContentLength"]),
            content_type=resp.get("ContentType", "application/octet-stream"),
        )

    def tag(self, key: str, status: FileStatus) -> None:
        self.s3.put_object_tagging(
            Bucket=self.bucket,
            Key=key,
            Tagging={"TagSet": [{"Key": "status", "Value": status}]},
        )

    def delete(self, key: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=key)


def _code(exc: ClientError) -> str:
    return str(exc.response.get("Error", {}).get("Code", ""))


# Single-table design
#   File:       PK=USER#<user_id>   SK=FILE#<file_id>
#   Share link: PK=SHARE#<token>    SK=META                      (expires_at = TTL)
#   Share ref:  PK=USER#<user_id>   SK=SHARE#<file_id>#<token>   (expires_at = TTL)
# The share ref lets "delete file" find and remove all of a file's links with one Query.


def _user_pk(user_id: str) -> str:
    return f"USER#{user_id}"


def _file_sk(file_id: str) -> str:
    return f"FILE#{file_id}"


def _share_pk(token: str) -> str:
    return f"SHARE#{token}"


class DynamoMetadataStore(MetadataStore):
    def __init__(self, table_name: str, region: str, *, resource: Any = None) -> None:
        dynamodb = resource or boto3.resource("dynamodb", region_name=region)
        self.table = dynamodb.Table(table_name)

    @staticmethod
    def _to_file(item: dict) -> FileRecord:
        return FileRecord(
            file_id=item["file_id"],
            owner_id=item["owner_id"],
            filename=item["filename"],
            content_type=item["content_type"],
            size=int(item["size"]),
            status=item["status"],
            created_at=item["created_at"],
            download_count=int(item.get("download_count", 0)),
            reject_reason=item.get("reject_reason"),
        )

    def put_file(self, record: FileRecord) -> None:
        item = {
            "PK": _user_pk(record.owner_id),
            "SK": _file_sk(record.file_id),
            "entity": "file",
            "file_id": record.file_id,
            "owner_id": record.owner_id,
            "filename": record.filename,
            "content_type": record.content_type,
            "size": record.size,
            "status": record.status,
            "created_at": record.created_at,
            "download_count": record.download_count,
        }
        if record.reject_reason:
            item["reject_reason"] = record.reject_reason
        self.table.put_item(Item=item)

    def get_file(self, owner_id: str, file_id: str) -> FileRecord | None:
        resp = self.table.get_item(Key={"PK": _user_pk(owner_id), "SK": _file_sk(file_id)})
        item = resp.get("Item")
        return self._to_file(item) if item else None

    def list_files(self, owner_id: str) -> list[FileRecord]:
        items: list[dict] = []
        kwargs: dict[str, Any] = {
            "KeyConditionExpression": Key("PK").eq(_user_pk(owner_id))
            & Key("SK").begins_with("FILE#")
        }
        while True:
            resp = self.table.query(**kwargs)
            items.extend(resp.get("Items", []))
            if "LastEvaluatedKey" not in resp:
                break
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        records = [self._to_file(i) for i in items]
        return sorted(records, key=lambda r: r.created_at, reverse=True)

    def update_file(
        self,
        owner_id: str,
        file_id: str,
        *,
        status: FileStatus,
        size: int | None = None,
        reject_reason: str | None = None,
    ) -> None:
        sets = ["#status = :status"]
        values: dict[str, Any] = {":status": status}
        if size is not None:
            sets.append("#size = :size")
            values[":size"] = size
        if reject_reason:
            sets.append("reject_reason = :reason")
            values[":reason"] = reject_reason
            expression = "SET " + ", ".join(sets)
        else:
            expression = "SET " + ", ".join(sets) + " REMOVE reject_reason"
        try:
            self.table.update_item(
                Key={"PK": _user_pk(owner_id), "SK": _file_sk(file_id)},
                UpdateExpression=expression,
                ExpressionAttributeNames={
                    "#status": "status",
                    **({"#size": "size"} if size is not None else {}),
                },
                ExpressionAttributeValues=values,
                ConditionExpression="attribute_exists(PK)",  # never re-create a deleted file
            )
        except ClientError as exc:
            if _code(exc) != "ConditionalCheckFailedException":
                raise
            log.info("file record gone before update", extra={"file_id": file_id})

    def delete_file(self, owner_id: str, file_id: str) -> None:
        refs = self.table.query(
            KeyConditionExpression=Key("PK").eq(_user_pk(owner_id))
            & Key("SK").begins_with(f"SHARE#{file_id}#")
        ).get("Items", [])
        with self.table.batch_writer() as batch:
            for ref in refs:
                batch.delete_item(Key={"PK": _share_pk(ref["token"]), "SK": "META"})
                batch.delete_item(Key={"PK": ref["PK"], "SK": ref["SK"]})
            batch.delete_item(Key={"PK": _user_pk(owner_id), "SK": _file_sk(file_id)})

    def put_share(self, link: ShareLink) -> None:
        common = {
            "token": link.token,
            "file_id": link.file_id,
            "owner_id": link.owner_id,
            "expires_at": link.expires_at,
            "created_at": link.created_at,
        }
        with self.table.batch_writer() as batch:
            batch.put_item(
                Item={
                    "PK": _share_pk(link.token),
                    "SK": "META",
                    "entity": "share",
                    "download_count": link.download_count,
                    **common,
                }
            )
            batch.put_item(
                Item={
                    "PK": _user_pk(link.owner_id),
                    "SK": f"SHARE#{link.file_id}#{link.token}",
                    "entity": "share_ref",
                    **common,
                }
            )

    def get_share(self, token: str) -> ShareLink | None:
        item = self.table.get_item(Key={"PK": _share_pk(token), "SK": "META"}).get("Item")
        if not item:
            return None
        return ShareLink(
            token=item["token"],
            file_id=item["file_id"],
            owner_id=item["owner_id"],
            expires_at=int(item["expires_at"]),
            created_at=item["created_at"],
            download_count=int(item.get("download_count", 0)),
        )

    def record_download(self, link: ShareLink) -> None:
        for key in (
            {"PK": _share_pk(link.token), "SK": "META"},
            {"PK": _user_pk(link.owner_id), "SK": _file_sk(link.file_id)},
        ):
            try:
                self.table.update_item(
                    Key=key,
                    UpdateExpression="ADD download_count :one",
                    ExpressionAttributeValues={":one": 1},
                    ConditionExpression="attribute_exists(PK)",
                )
            except ClientError as exc:
                if _code(exc) != "ConditionalCheckFailedException":
                    raise
