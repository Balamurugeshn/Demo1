import secrets
import time

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from app.api import auth
from app.main import app


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(auth, "get_engine", lambda: engine)
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(48))
    with TestClient(app) as test:
        yield test
    engine.dispose()


def bearer(value):
    return {"Authorization": "Bearer " + value}


def test_refresh_is_distinct_and_has_fixed_expiry(client):
    login = {"email": "eden@example.com", "password": secrets.token_urlsafe(20)}
    registered = client.post("/api/auth/register", json={**login, "name": "Eden"})
    assert registered.status_code == 201 and "refresh_token" not in registered.json()
    result = client.post("/api/auth/login", json=login, headers={"X-Eden-Refresh": "1"})
    assert "no-store" in result.headers["cache-control"]
    pair = result.json()
    assert client.get("/api/auth/me", headers=bearer(pair["refresh_token"])).status_code == 401
    assert client.post("/api/auth/refresh", headers=bearer(pair["access_token"])).status_code == 401
    renewed = client.post("/api/auth/refresh", headers=bearer(pair["refresh_token"]))
    assert renewed.status_code == 200 and "refresh_token" not in renewed.json()
    assert renewed.json()["user"] == pair["user"]
    claims = jwt.decode(pair["refresh_token"], auth.secret(), algorithms=["HS256"], audience="eden-refresh")
    assert claims["exp"] - claims["iat"] == 7 * 86400
    expired = jwt.encode({**claims, "exp": int(time.time()) - 1}, auth.secret(), algorithm="HS256")
    assert client.post("/api/auth/refresh", headers=bearer(expired)).status_code == 401


def test_google_session(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test")
    monkeypatch.setattr(auth.id_token, "verify_oauth2_token", lambda *args: {
        "sub": "example", "email_verified": True, "email": "tester@example.com"})
    result = client.post("/api/auth/google", json={"credential": "test"}, headers={"X-Eden-Refresh": "1"})
    renewed = client.post("/api/auth/refresh", headers=bearer(result.json()["refresh_token"]))
    assert renewed.json()["user"]["email"] == "tester@example.com"
