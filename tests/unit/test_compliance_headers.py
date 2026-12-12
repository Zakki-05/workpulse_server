from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


def test_security_and_privacy_headers_present() -> None:
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "geolocation=(self)" in res.headers["Permissions-Policy"]
    assert "microphone=()" in res.headers["Permissions-Policy"]
    assert "default-src 'none'" in res.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in res.headers["Content-Security-Policy"]
    assert res.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert res.headers["Cross-Origin-Resource-Policy"] == "same-origin"


def test_hsts_header_enabled_in_production(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "APP_ENV", "production")
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    assert "Strict-Transport-Security" in res.headers


def test_cors_does_not_allow_wildcard_methods_or_headers_with_credentials() -> None:
    cors_middlewares = [m for m in app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors_middlewares) == 1
    opts = cors_middlewares[0].kwargs
    assert opts.get("allow_credentials") is True
    assert "*" not in opts.get("allow_methods", [])
    assert "*" not in opts.get("allow_headers", [])
