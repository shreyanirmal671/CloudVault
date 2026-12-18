"""Authentication: a dev header for local work, Cognito access tokens on AWS."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import jwt
from fastapi import HTTPException, Request, status

from .config import Settings

log = logging.getLogger(__name__)

DEV_USER_HEADER = "X-Dev-User"
DEFAULT_DEV_USER = "dev-user"
USER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.@-]{1,128}$")


@dataclass(frozen=True)
class User:
    id: str


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


class InvalidTokenError(Exception):
    pass


class CognitoVerifier:
    """Verifies Cognito access tokens. Signing keys are fetched once and cached."""

    def __init__(self, region: str, user_pool_id: str, app_client_id: str) -> None:
        self.issuer = f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"
        self.client_id = app_client_id
        self.jwks = jwt.PyJWKClient(
            f"{self.issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600, timeout=5
        )

    def verify(self, token: str) -> dict:
        try:
            signing_key = self.jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={
                    "require": ["exp", "iat", "iss", "sub", "token_use", "client_id"],
                    # Cognito access tokens have no "aud"; client_id is checked below.
                    "verify_aud": False,
                },
                leeway=30,
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(str(exc)) from exc
        if claims.get("token_use") != "access":
            raise InvalidTokenError("not an access token")
        if claims.get("client_id") != self.client_id:
            raise InvalidTokenError("token issued for another client")
        return claims


class Authenticator:
    def __init__(self, settings: Settings, verifier: CognitoVerifier | None = None) -> None:
        self.mode = settings.auth_mode
        self.verifier = verifier
        if self.mode == "cognito" and self.verifier is None:
            self.verifier = CognitoVerifier(
                settings.aws_region,
                settings.cognito_user_pool_id,
                settings.cognito_app_client_id,
            )
        if self.mode == "dev":
            log.warning(
                "AUTH_MODE=dev: the X-Dev-User header is trusted without checks. "
                "Never use dev auth outside a local machine."
            )

    def __call__(self, request: Request) -> User:
        if self.mode == "dev":
            user_id = request.headers.get(DEV_USER_HEADER, DEFAULT_DEV_USER).strip()
            if not USER_ID_PATTERN.match(user_id):
                raise _unauthorized("Invalid dev user")
            return User(id=user_id)

        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise _unauthorized()
        assert self.verifier is not None  # noqa: S101 - set in __init__ for cognito mode
        try:
            claims = self.verifier.verify(token.strip())
        except InvalidTokenError as exc:
            log.info("rejected token: %s", exc)
            raise _unauthorized("Invalid token") from exc
        sub = claims["sub"]
        if not USER_ID_PATTERN.match(sub):
            raise _unauthorized("Invalid token")
        return User(id=sub)


def current_user(request: Request) -> User:
    """FastAPI dependency: the authenticated user for this request."""
    authenticator: Authenticator = request.app.state.authenticator
    return authenticator(request)
