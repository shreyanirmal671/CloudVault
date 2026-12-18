"""API tests in local mode (temp dir + temp SQLite)."""

from __future__ import annotations

import io
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import PDF_BYTES, PNG_BYTES, create_and_upload, local_settings

ALICE = {"X-Dev-User": "alice"}
BOB = {"X-Dev-User": "bob"}


def test_health_needs_no_auth(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert resp.headers["X-Request-ID"]
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


def test_request_id_is_propagated(client: TestClient) -> None:
    resp = client.get("/api/health", headers={"X-Request-ID": "abc-123"})
    assert resp.headers["X-Request-ID"] == "abc-123"
    bad = client.get("/api/health", headers={"X-Request-ID": "bad id with spaces"})
    assert bad.headers["X-Request-ID"] != "bad id with spaces"


def test_upload_flow_marks_file_ready(client: TestClient) -> None:
    uploaded = create_and_upload(client)
    assert uploaded["status"] == "ready"
    assert uploaded["size"] == len(PDF_BYTES)

    files = client.get("/api/files", headers=ALICE).json()["files"]
    assert [f["id"] for f in files] == [uploaded["id"]]
    assert files[0]["name"] == "report.pdf"
    assert files[0]["content_type"] == "application/pdf"


def test_create_returns_local_upload_target(client: TestClient) -> None:
    resp = client.post(
        "/api/files",
        json={"filename": "a.png", "content_type": "image/png", "size": 10},
        headers=ALICE,
    )
    body = resp.json()
    assert resp.status_code == 201
    assert body["upload"]["url"].endswith(f"/api/files/{body['file_id']}/content")
    assert body["upload"]["method"] == "POST"
    assert body["upload"]["target"] == "api"
    files = client.get("/api/files", headers=ALICE).json()["files"]
    assert files[0]["status"] == "pending"


def test_list_is_empty_for_new_user(client: TestClient) -> None:
    assert client.get("/api/files", headers=BOB).json() == {"files": []}


def test_default_dev_user_and_invalid_dev_user(client: TestClient) -> None:
    create_and_upload(client, user="dev-user")
    assert len(client.get("/api/files").json()["files"]) == 1
    assert client.get("/api/files", headers={"X-Dev-User": "../etc"}).status_code == 401


@pytest.mark.parametrize(
    ("content_type", "size", "status"),
    [
        ("application/x-msdownload", 100, 415),
        ("text/html", 100, 415),
        ("application/pdf", 26 * 1024 * 1024, 413),
        ("application/pdf", 0, 422),
    ],
)
def test_type_and_size_rejection(client: TestClient, content_type: str, size: int, status: int):
    resp = client.post(
        "/api/files",
        json={"filename": "x", "content_type": content_type, "size": size},
        headers=ALICE,
    )
    assert resp.status_code == status


def test_content_type_aliases_are_accepted(client: TestClient) -> None:
    resp = client.post(
        "/api/files",
        json={"filename": "a.zip", "content_type": "application/x-zip-compressed", "size": 5},
        headers=ALICE,
    )
    assert resp.status_code == 201


def test_wrong_bytes_are_rejected_by_processing(client: TestClient) -> None:
    uploaded = create_and_upload(
        client, filename="fake.png", content_type="image/png", data=PDF_BYTES
    )
    assert uploaded["status"] == "rejected"
    assert uploaded["reject_reason"] == "file content does not match its type"
    share = client.post(f"/api/files/{uploaded['id']}/share", headers=ALICE)
    assert share.status_code == 409


def test_text_files_are_checked(client: TestClient) -> None:
    good = create_and_upload(
        client, filename="n.txt", content_type="text/plain", data="héllo".encode()
    )
    bad = create_and_upload(client, filename="b.txt", content_type="text/plain", data=b"\x00\x01")
    assert good["status"] == "ready"
    assert bad["status"] == "rejected"


def test_upload_larger_than_declared_is_refused(client: TestClient) -> None:
    created = client.post(
        "/api/files",
        json={"filename": "a.png", "content_type": "image/png", "size": 10},
        headers=ALICE,
    ).json()
    resp = client.post(
        created["upload"]["url"],
        files={"file": ("a.png", io.BytesIO(PNG_BYTES), "image/png")},
        headers=ALICE,
    )
    assert resp.status_code == 413


def test_upload_twice_conflicts(client: TestClient) -> None:
    uploaded = create_and_upload(client)
    resp = client.post(
        f"/api/files/{uploaded['id']}/content",
        files={"file": ("r.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
        headers=ALICE,
    )
    assert resp.status_code == 409


def test_filenames_are_made_safe(client: TestClient) -> None:
    uploaded = create_and_upload(client, filename="../../etc/pass\x00wd.pdf")
    assert uploaded["name"] == "passwd.pdf"


def test_owner_isolation(client: TestClient) -> None:
    uploaded = create_and_upload(client, user="alice")
    file_id = uploaded["id"]

    assert client.get("/api/files", headers=BOB).json()["files"] == []
    assert client.delete(f"/api/files/{file_id}", headers=BOB).status_code == 404
    assert client.post(f"/api/files/{file_id}/share", headers=BOB).status_code == 404
    resp = client.post(
        f"/api/files/{file_id}/content",
        files={"file": ("x.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
        headers=BOB,
    )
    assert resp.status_code == 404
    # Alice still has her file.
    assert len(client.get("/api/files", headers=ALICE).json()["files"]) == 1


def test_delete_removes_file_and_links(client: TestClient) -> None:
    uploaded = create_and_upload(client)
    token = client.post(f"/api/files/{uploaded['id']}/share", headers=ALICE).json()["token"]

    assert client.delete(f"/api/files/{uploaded['id']}", headers=ALICE).status_code == 204
    assert client.get("/api/files", headers=ALICE).json()["files"] == []
    assert client.get(f"/api/s/{token}").status_code == 404
    assert client.delete(f"/api/files/{uploaded['id']}", headers=ALICE).status_code == 404


def test_invalid_file_id_is_rejected(client: TestClient) -> None:
    assert client.delete("/api/files/not-a-valid-id", headers=ALICE).status_code == 422


def test_share_link_create_and_download(client: TestClient, caplog) -> None:
    uploaded = create_and_upload(client)
    before = int(time.time())
    resp = client.post(f"/api/files/{uploaded['id']}/share", json={"ttl_hours": 2}, headers=ALICE)
    assert resp.status_code == 201
    share = resp.json()
    assert share["url"].endswith(f"/api/s/{share['token']}")

    from datetime import datetime

    expires = datetime.fromisoformat(share["expires_at"]).timestamp()
    assert before + 2 * 3600 <= expires <= int(time.time()) + 2 * 3600

    with caplog.at_level("INFO"):
        download = client.get(f"/api/s/{share['token']}")  # no auth header
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    assert download.headers["content-type"] == "application/pdf"
    assert download.headers["content-disposition"].startswith("attachment;")
    assert 'filename="report.pdf"' in download.headers["content-disposition"]
    # The owner is notified (LogNotifier locally) and the token never reaches the logs.
    assert any("was downloaded" in r.getMessage() for r in caplog.records)
    app_records = [r for r in caplog.records if r.name != "httpx"]  # httpx is the test client
    assert all(share["token"] not in str(vars(r)) for r in app_records)

    files = client.get("/api/files", headers=ALICE).json()["files"]
    assert files[0]["download_count"] == 1


def test_share_uses_default_ttl(client: TestClient) -> None:
    uploaded = create_and_upload(client)
    share = client.post(f"/api/files/{uploaded['id']}/share", headers=ALICE).json()
    from datetime import datetime

    hours = (datetime.fromisoformat(share["expires_at"]).timestamp() - time.time()) / 3600
    assert 23.9 < hours <= 24


@pytest.mark.parametrize("ttl", [0, 169])
def test_share_ttl_limits(client: TestClient, ttl: int) -> None:
    uploaded = create_and_upload(client)
    resp = client.post(f"/api/files/{uploaded['id']}/share", json={"ttl_hours": ttl}, headers=ALICE)
    assert resp.status_code == 422


def test_pending_file_cannot_be_shared(client: TestClient) -> None:
    created = client.post(
        "/api/files",
        json={"filename": "a.pdf", "content_type": "application/pdf", "size": 10},
        headers=ALICE,
    ).json()
    assert client.post(f"/api/files/{created['file_id']}/share", headers=ALICE).status_code == 409


def test_expired_link_returns_410(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    uploaded = create_and_upload(client)
    token = client.post(
        f"/api/files/{uploaded['id']}/share", json={"ttl_hours": 1}, headers=ALICE
    ).json()["token"]
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 3601)
    resp = client.get(f"/api/s/{token}")
    assert resp.status_code == 410
    assert resp.json() == {"detail": "Link has expired"}


@pytest.mark.parametrize(
    "token", ["unknown-token-that-is-long-enough", "short", "bad$chars-xxxxxxxxxxxx"]
)
def test_unknown_link_returns_404(client: TestClient, token: str) -> None:
    assert client.get(f"/api/s/{token}").status_code == 404


def test_public_api_url_is_used_for_links(tmp_path) -> None:
    settings = local_settings(tmp_path, public_api_url="https://api.example.test/")
    with TestClient(create_app(settings)) as test_client:
        resp = test_client.post(
            "/api/files",
            json={"filename": "a.pdf", "content_type": "application/pdf", "size": 5},
        )
    assert resp.json()["upload"]["url"].startswith("https://api.example.test/api/files/")


def test_unhandled_errors_return_generic_500(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(local_settings(tmp_path))

    def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(app.state.services.metadata, "list_files", boom)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        resp = test_client.get("/api/files")
    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal server error"}
    assert "X-Request-ID" in resp.headers


def test_cors_preflight(client: TestClient) -> None:
    resp = client.options(
        "/api/files",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-dev-user,content-type",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:3000"
