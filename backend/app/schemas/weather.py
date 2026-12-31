from datetime import date

from pydantic import BaseModel, Field


class DailyWeather(BaseModel):
    date: date
    temperature_max_c: float | None = None
    temperature_min_c: float | None = None
    precipitation_probability_max: int | None = None
    wind_speed_max_kmh: float | None = None
    weather_code: int | None = None


class WeatherResponse(BaseModel):
    city: str
    country: str | None = None
    latitude: float
    longitude: float
    timezone: str
    forecast: list[DailyWeather] = Field(default_factory=list)
    source: str = "Open-Meteo"
