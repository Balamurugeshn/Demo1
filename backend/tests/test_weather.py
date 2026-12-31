from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.api import routes
from app.main import app

client = TestClient(app)


def test_weather_rejects_dates_outside_forecast_window() -> None:
    future = date.today() + timedelta(days=30)
    response = client.get(
        "/api/weather",
        params={
            "city": "Chennai",
            "start_date": future.isoformat(),
            "end_date": future.isoformat(),
        },
    )

    assert response.status_code == 422
    assert "Open-Meteo forecast is available" in response.json()["detail"]


def test_weather_returns_forecast(monkeypatch) -> None:
    async def fake_forecast(city: str, start_date: date, end_date: date):
        return {
            "city": city,
            "country": "India",
            "latitude": 13.08,
            "longitude": 80.27,
            "timezone": "Asia/Kolkata",
            "forecast": [],
            "source": "Open-Meteo",
        }

    monkeypatch.setattr(routes, "get_weather_forecast", fake_forecast)
    response = client.get("/api/weather", params={"city": "Chennai"})

    assert response.status_code == 200
    assert response.json()["city"] == "Chennai"
    assert response.json()["source"] == "Open-Meteo"
