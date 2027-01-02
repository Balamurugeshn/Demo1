from datetime import date, timedelta
from typing import Any
import logging

from app.services.places import search_city

import httpx
from fastapi import HTTPException, status

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT_SECONDS = 15.0
MAX_FORECAST_DAYS = 16
logger = logging.getLogger(__name__)


async def get_weather_forecast(
    city: str,
    start_date: date,
    end_date: date,
) -> dict[str, Any]:
    today = date.today()
    last_supported_date = today + timedelta(days=MAX_FORECAST_DAYS - 1)

    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end_date must be on or after start_date.",
        )
    if start_date < today or end_date > last_supported_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Open-Meteo forecast is available for dates from today through "
                f"{last_supported_date.isoformat()}. Choose dates within this range."
            ),
        )

    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        try:
            # Open-Meteo's name lookup can miss neighborhoods and named attractions.
            # Reuse the map provider's cached coordinates if there is no exact match.
            location = None
            try:
                location_response = await client.get(
                    GEOCODING_URL,
                    params={"name": city, "count": 1, "language": "en", "format": "json"},
                )
                location_response.raise_for_status()
                locations = location_response.json().get("results") or []
                if locations:
                    location = locations[0]
            except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
                logger.warning("Weather location lookup unavailable: %s", type(exc).__name__)
            if not location:
                location = await search_city(city)
            forecast_response = await client.get(
                FORECAST_URL,
                params={
                    "latitude": location["latitude"],
                    "longitude": location["longitude"],
                    "daily": (
                        "temperature_2m_max,temperature_2m_min,"
                        "precipitation_probability_max,wind_speed_10m_max,weather_code"
                    ),
                    "temperature_unit": "celsius",
                    "wind_speed_unit": "kmh",
                    "timezone": "auto",
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                },
            )
            forecast_response.raise_for_status()
            forecast_data = forecast_response.json()
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="The weather service timed out. Please try again.",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="The weather service is temporarily unavailable.",
            ) from exc
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="The weather service returned an unexpected response.",
            ) from exc

    daily = forecast_data.get("daily", {})
    dates = daily.get("time", [])
    forecast = []
    for index, forecast_date in enumerate(dates):
        forecast.append(
            {
                "date": forecast_date,
                "temperature_max_c": _at(daily, "temperature_2m_max", index),
                "temperature_min_c": _at(daily, "temperature_2m_min", index),
                "precipitation_probability_max": _at(
                    daily, "precipitation_probability_max", index
                ),
                "wind_speed_max_kmh": _at(daily, "wind_speed_10m_max", index),
                "weather_code": _at(daily, "weather_code", index),
            }
        )

    return {
        "city": location.get("name", city),
        "country": location.get("country"),
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "timezone": forecast_data.get("timezone", "UTC"),
        "forecast": forecast,
        "source": "Open-Meteo",
    }


def _at(data: dict[str, Any], key: str, index: int) -> Any:
    values = data.get(key) or []
    return values[index] if index < len(values) else None
