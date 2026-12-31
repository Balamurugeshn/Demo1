from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_places_requires_valid_city() -> None:
    response = client.get("/api/places", params={"city": "x"})
    assert response.status_code == 422


def test_weather_rejects_dates_outside_forecast_window() -> None:
    future = date.today() + timedelta(days=30)
    response = client.get(
        "/api/weather",
        params={"city": "Chennai", "start_date": future.isoformat(), "end_date": future.isoformat()},
    )
    assert response.status_code == 422


def test_trip_plan_rejects_invalid_date_order() -> None:
    response = client.post(
        "/api/trips/plan",
        json={
            "origin": "Chennai", "destination": "Madurai",
            "start_date": "2027-01-05", "end_date": "2027-01-02",
            "travelers": 2, "budget": 20000, "currency": "INR",
        },
    )
    assert response.status_code == 422
