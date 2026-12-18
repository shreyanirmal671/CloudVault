"""Cognito access-token checks with a locally generated RSA key and a mocked JWKS."""

from __future__ import annotations

import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import local_settings

REGION = "ap-south-1"
POOL_ID = "ap-south-1_TestPool"
CLIENT_ID = "test-app-client"
ISSUER = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL_ID}"
KID = "test-key-1"


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


SIGNING_KEY = _key()
OTHER_KEY = _key()


def _jwks() -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(SIGNING_KEY.public_key(), as_dict=True)
    jwk.update({"kid": KID, "alg": "RS256", "use": "sig"})
    return {"keys": [jwk]}


def make_token(key=SIGNING_KEY, kid: str = KID, **overrides) -> str:
    now = int(time.time())
    claims = {
        "sub": "8f1c2d3e-0000-4000-8000-1234567890ab",
        "iss": ISSUER,
        "client_id": CLIENT_ID,
        "token_use": "access",
        "scope": "openid email",
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


@pytest.fixture
def jwks_calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []

    def fake_fetch(self) -> dict:
        assert self.uri == f"{ISSUER}/.well-known/jwks.json"
        calls.append(1)
        return _jwks()

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", fake_fetch)
    return calls


@pytest.fixture
def client(tmp_path: Path, jwks_calls) -> TestClient:
    settings = local_settings(
        tmp_path,
        auth_mode="cognito",
        cognito_user_pool_id=POOL_ID,
        cognito_app_client_id=CLIENT_ID,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _get(client: TestClient, token: str | None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.get("/api/files", headers=headers)


def test_valid_token_is_accepted_and_keys_are_cached(client: TestClient, jwks_calls) -> None:
    assert _get(client, make_token()).status_code == 200
    assert _get(client, make_token()).status_code == 200
    assert len(jwks_calls) == 1


def test_user_id_is_the_sub_claim(client: TestClient) -> None:
    token = make_token(sub="11111111-2222-4333-8444-555555555555")
    resp = client.post(
        "/api/files",
        json={"filename": "a.pdf", "content_type": "application/pdf", "size": 5},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    other = make_token(sub="99999999-2222-4333-8444-555555555555")
    assert _get(client, other).json()["files"] == []
    assert len(_get(client, token).json()["files"]) == 1


def test_dev_header_is_ignored_in_cognito_mode(client: TestClient) -> None:
    assert client.get("/api/files", headers={"X-Dev-User": "alice"}).status_code == 401


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(
            make_token(iss="https://cognito-idp.ap-south-1.amazonaws.com/other"), id="wrong-issuer"
        ),
        pytest.param(
            make_token(iat=int(time.time()) - 7200, exp=int(time.time()) - 3600), id="expired"
        ),
        pytest.param(make_token(client_id="another-client"), id="wrong-client"),
        pytest.param(make_token(token_use="id"), id="id-token"),
        pytest.param(make_token(client_id=None), id="no-client-id"),
        pytest.param(make_token(key=OTHER_KEY), id="wrong-signature"),
        pytest.param(make_token(kid="unknown-kid"), id="unknown-kid"),
        pytest.param("not-a-jwt", id="garbage"),
    ],
)
def test_bad_tokens_are_rejected(client: TestClient, token: str) -> None:
    resp = _get(client, token)
    assert resp.status_code == 401
    assert resp.headers["WWW-Authenticate"] == "Bearer"


def test_missing_or_malformed_header_is_rejected(client: TestClient) -> None:
    assert _get(client, None).status_code == 401
    assert client.get("/api/files", headers={"Authorization": "Basic abc"}).status_code == 401


def test_hs256_token_is_rejected(client: TestClient) -> None:
    token = jwt.encode(
        {
            "sub": "x",
            "iss": ISSUER,
            "client_id": CLIENT_ID,
            "token_use": "access",
            "iat": int(time.time()),
            "exp": int(time.time()) + 60,
        },
        "a-shared-secret-that-is-long-enough-for-hs256",
        algorithm="HS256",
        headers={"kid": KID},
    )
    assert _get(client, token).status_code == 401


def test_health_needs_no_token(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 200
