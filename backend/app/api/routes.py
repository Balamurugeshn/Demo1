from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.database.engine import get_engine
from app.schemas.weather import WeatherResponse
from app.services.weather import get_weather_forecast

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}


@router.get("/health/database", tags=["Health"])
def database_health_check() -> dict[str, str]:
    try:
        engine = get_engine()
        with Session(engine) as session:
            session.exec(text("SELECT 1"))
        return {"status": "connected"}
    except (RuntimeError, SQLAlchemyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured or is unavailable.",
        ) from exc


@router.get("/weather", response_model=WeatherResponse, tags=["Travel Data"])
async def weather_forecast(
    city: str = Query(min_length=2, max_length=100),
    start_date: date = Query(default_factory=date.today),
    end_date: date = Query(default_factory=lambda: date.today() + timedelta(days=3)),
) -> WeatherResponse:
    """Return a real daily forecast from Open-Meteo for a city and date range."""
    return await get_weather_forecast(city, start_date, end_date)
