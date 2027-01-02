from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_check_returns_healthy() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_root_endpoint_returns_welcome_message() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Eden Travel Assistant API is running." in response.json()["message"]
