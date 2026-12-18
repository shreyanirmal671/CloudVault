"""Local backends: files on disk and metadata in SQLite. No extra services needed."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from .base import (
    BlobInfo,
    BlobStore,
    FileRecord,
    FileStatus,
    MetadataStore,
    ShareLink,
    UploadTarget,
)

CHUNK_SIZE = 1024 * 1024


class UploadTooLargeError(Exception):
    pass


class LocalBlobStore(BlobStore):
    """Stores blobs under <data_dir>/blobs/<key>, with a small JSON sidecar for metadata."""

    def __init__(self, data_dir: Path) -> None:
        self.root = (Path(data_dir) / "blobs").resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        # Defence in depth: keys are validated already, but never leave the root.
        if not path.is_relative_to(self.root):
            raise ValueError("invalid key")
        return path

    def _meta_path(self, key: str) -> Path:
        path = self._path(key)
        return path.with_name(path.name + ".meta.json")

    def create_upload_target(
        self, key: str, content_type: str, max_bytes: int, *, api_upload_url: str
    ) -> UploadTarget:
        return UploadTarget(url=api_upload_url, method="POST", fields={}, target="api")

    def save(self, key: str, stream: BinaryIO, content_type: str, max_bytes: int) -> int:
        """Write the stream to disk, refusing more than max_bytes. Returns bytes written."""
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        written = 0
        try:
            with tmp.open("wb") as out:
                while chunk := stream.read(CHUNK_SIZE):
                    written += len(chunk)
                    if written > max_bytes:
                        raise UploadTooLargeError
                    out.write(chunk)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        self._meta_path(key).write_text(json.dumps({"content_type": content_type, "tags": {}}))
        return written

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def download_url(self, key: str, filename: str, content_type: str) -> str | None:
        return None  # the API streams local files itself

    def head(self, key: str) -> BlobInfo | None:
        path = self._path(key)
        if not path.is_file():
            return None
        meta = self._read_meta(key)
        return BlobInfo(
            size=path.stat().st_size,
            content_type=meta.get("content_type", "application/octet-stream"),
        )

    def tags(self, key: str) -> dict[str, str]:
        return self._read_meta(key).get("tags", {})

    def tag(self, key: str, status: FileStatus) -> None:
        meta = self._read_meta(key)
        meta.setdefault("tags", {})["status"] = status
        self._meta_path(key).write_text(json.dumps(meta))

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
        self._meta_path(key).unlink(missing_ok=True)

    def _read_meta(self, key: str) -> dict:
        try:
            return json.loads(self._meta_path(key).read_text())
        except FileNotFoundError:
            return {}


_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    owner_id TEXT NOT NULL,
    file_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    size INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    download_count INTEGER NOT NULL DEFAULT 0,
    reject_reason TEXT,
    PRIMARY KEY (owner_id, file_id)
);
CREATE TABLE IF NOT EXISTS shares (
    token TEXT PRIMARY KEY,
    file_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    download_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS shares_by_file ON shares (owner_id, file_id);
"""

_FILE_COLUMNS = (
    "file_id, owner_id, filename, content_type, size, status, created_at, "
    "download_count, reject_reason"
)


class LocalMetadataStore(MetadataStore):
    """SQLite metadata store (stdlib sqlite3)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                with conn:  # commits or rolls back
                    yield conn
            finally:
                conn.close()

    @staticmethod
    def _to_file(row: sqlite3.Row) -> FileRecord:
        return FileRecord(**dict(row))

    def put_file(self, record: FileRecord) -> None:
        with self._conn() as conn:
            conn.execute(
                f"INSERT OR REPLACE INTO files ({_FILE_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?)",  # noqa: S608
                (
                    record.file_id,
                    record.owner_id,
                    record.filename,
                    record.content_type,
                    record.size,
                    record.status,
                    record.created_at,
                    record.download_count,
                    record.reject_reason,
                ),
            )

    def get_file(self, owner_id: str, file_id: str) -> FileRecord | None:
        with self._conn() as conn:
            row = conn.execute(
                f"SELECT {_FILE_COLUMNS} FROM files WHERE owner_id=? AND file_id=?",  # noqa: S608
                (owner_id, file_id),
            ).fetchone()
        return self._to_file(row) if row else None

    def list_files(self, owner_id: str) -> list[FileRecord]:
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT {_FILE_COLUMNS} FROM files WHERE owner_id=? "  # noqa: S608
                "ORDER BY created_at DESC",
                (owner_id,),
            ).fetchall()
        return [self._to_file(r) for r in rows]

    def update_file(
        self,
        owner_id: str,
        file_id: str,
        *,
        status: FileStatus,
        size: int | None = None,
        reject_reason: str | None = None,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE files SET status=?, size=COALESCE(?, size), reject_reason=? "
                "WHERE owner_id=? AND file_id=?",
                (status, size, reject_reason, owner_id, file_id),
            )

    def delete_file(self, owner_id: str, file_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM shares WHERE owner_id=? AND file_id=?", (owner_id, file_id))
            conn.execute("DELETE FROM files WHERE owner_id=? AND file_id=?", (owner_id, file_id))

    def put_share(self, link: ShareLink) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO shares (token, file_id, owner_id, expires_at, created_at, "
                "download_count) VALUES (?,?,?,?,?,?)",
                (
                    link.token,
                    link.file_id,
                    link.owner_id,
                    link.expires_at,
                    link.created_at,
                    link.download_count,
                ),
            )

    def get_share(self, token: str) -> ShareLink | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT token, file_id, owner_id, expires_at, created_at, download_count "
                "FROM shares WHERE token=?",
                (token,),
            ).fetchone()
        return ShareLink(**dict(row)) if row else None

    def record_download(self, link: ShareLink) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE shares SET download_count = download_count + 1 WHERE token=?",
                (link.token,),
            )
            conn.execute(
                "UPDATE files SET download_count = download_count + 1 "
                "WHERE owner_id=? AND file_id=?",
                (link.owner_id, link.file_id),
            )
