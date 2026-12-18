"""The Lambda entry point serves the same FastAPI app through Mangum."""

from __future__ import annotations

import importlib
import json
import sys

import pytest

from app.config import get_settings


def _http_api_event(path: str) -> dict:
    """A minimal API Gateway HTTP API (payload v2.0) event."""
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": "abc123.execute-api.ap-south-1.amazonaws.com"},
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "abc123",
            "domainName": "abc123.execute-api.ap-south-1.amazonaws.com",
            "http": {
                "method": "GET",
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.1",
                "userAgent": "pytest",
            },
            "requestId": "req-1",
            "routeKey": "$default",
            "stage": "$default",
            "time": "18/Dec/2026:10:00:00 +0000",
            "timeEpoch": 1797588000000,
        },
        "isBase64Encoded": False,
    }


def _import_handler():
    get_settings.cache_clear()
    sys.modules.pop("app.lambda_handler", None)
    try:
        return importlib.import_module("app.lambda_handler")
    finally:
        get_settings.cache_clear()
        sys.modules.pop("app.lambda_handler", None)


def test_lambda_handler_serves_health(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "ap-south-1_TestPool")
    monkeypatch.setenv("COGNITO_APP_CLIENT_ID", "test-client")
    module = _import_handler()
    response = module.handler(_http_api_event("/api/health"), _Context())
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"status": "ok"}


def test_lambda_handler_refuses_dev_auth(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AUTH_MODE", "dev")
    with pytest.raises(RuntimeError, match="AUTH_MODE=cognito"):
        _import_handler()


class _Context:
    function_name = "cloudvault-api"
    aws_request_id = "req-1"
