from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.agents.graph import travel_graph
from app.database.engine import get_engine
from app.models import Itinerary, Trip, TripResult
from app.schemas.trip import TripPlanRequest, TripPlanResponse
from app.schemas.weather import WeatherResponse
from app.services.places import search_attractions, search_city
from app.services.routing import get_route
from app.services.weather import get_weather_forecast

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}


@router.get("/health/database", tags=["Health"])
def database_health_check() -> dict[str, str]:
    try:
        with Session(get_engine()) as session:
            session.exec(text("SELECT 1"))
        return {"status": "connected"}
    except (RuntimeError, SQLAlchemyError) as exc:
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc


@router.get("/weather", response_model=WeatherResponse, tags=["Travel Data"])
async def weather_forecast(
    city: str = Query(min_length=2, max_length=100),
    start_date: date = Query(default_factory=date.today),
    end_date: date = Query(default_factory=lambda: date.today() + timedelta(days=3)),
) -> WeatherResponse:
    return await get_weather_forecast(city, start_date, end_date)


@router.get("/places", tags=["Travel Data"])
async def places_search(
    city: str = Query(min_length=2, max_length=100),
    limit: int = Query(default=12, ge=1, le=30),
) -> dict:
    location = await search_city(city)
    places = await search_attractions(city, limit)
    return {"location": location, "places": places, "source": "OpenStreetMap"}


@router.get("/routes", tags=["Travel Data"])
async def route_search(
    origin_lat: float,
    origin_lon: float,
    destination_lat: float,
    destination_lon: float,
) -> dict:
    route = await get_route((origin_lat, origin_lon), (destination_lat, destination_lon))
    return {"route": route}


@router.post("/trips/plan", response_model=TripPlanResponse, tags=["Trips"])
async def create_trip_plan(payload: TripPlanRequest) -> TripPlanResponse:
    state = await travel_graph.ainvoke({
        "request": payload.model_dump(),
        "agent_status": {},
        "notes": [],
    })
    try:
        with Session(get_engine()) as session:
            trip = Trip(
                origin=payload.origin,
                destination=payload.destination,
                start_date=payload.start_date,
                end_date=payload.end_date,
                travelers=payload.travelers,
                budget=payload.budget,
                currency=payload.currency,
            )
            session.add(trip)
            session.flush()
            for day in state.get("itinerary", []):
                session.add(Itinerary(
                    trip_id=trip.id,
                    day_number=day["day_number"],
                    activities=day.get("activities", []),
                ))
            session.add(TripResult(
                trip_id=trip.id,
                weather_data=state.get("weather", {}),
                budget_data=state.get("budget", {}),
                final_plan={
                    "places": state.get("places", []),
                    "routes": state.get("routes", []),
                    "intercity_route": state.get("intercity_route"),
                    "itinerary": state.get("itinerary", []),
                    "agent_status": state.get("agent_status", {}),
                    "notes": state.get("notes", []),
                },
            ))
            session.commit()
            trip_id = str(trip.id)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Could not save trip to PostgreSQL.") from exc

    return TripPlanResponse(
        trip_id=trip_id,
        origin=payload.origin,
        destination=payload.destination,
        start_date=payload.start_date,
        end_date=payload.end_date,
        travelers=payload.travelers,
        currency=payload.currency,
        weather=state.get("weather", {}),
        places=state.get("places", []),
        routes=state.get("routes", []),
        intercity_route=state.get("intercity_route"),
        itinerary=state.get("itinerary", []),
        budget=state.get("budget", {}),
        agent_status=state.get("agent_status", {}),
        notes=state.get("notes", []),
    )


@router.get("/trips", tags=["Trips"])
def list_trips() -> list[dict]:
    with Session(get_engine()) as session:
        trips = session.exec(select(Trip).order_by(Trip.created_at.desc())).all()
        return [trip.model_dump(mode="json") for trip in trips]


@router.get("/trips/{trip_id}", tags=["Trips"])
def get_trip(trip_id: UUID) -> dict:
    with Session(get_engine()) as session:
        trip = session.get(Trip, trip_id)
        if trip is None:
            raise HTTPException(status_code=404, detail="Trip not found.")
        itineraries = session.exec(
            select(Itinerary).where(Itinerary.trip_id == trip_id).order_by(Itinerary.day_number)
        ).all()
        saved = session.exec(select(TripResult).where(TripResult.trip_id == trip_id)).first()
        return {
            "trip": trip.model_dump(mode="json"),
            "itineraries": [item.model_dump(mode="json") for item in itineraries],
            "result": saved.model_dump(mode="json") if saved else None,
        }


@router.delete("/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Trips"])
def delete_trip(trip_id: UUID) -> None:
    with Session(get_engine()) as session:
        trip = session.get(Trip, trip_id)
        if trip is None:
            raise HTTPException(status_code=404, detail="Trip not found.")
        for item in session.exec(select(Itinerary).where(Itinerary.trip_id == trip_id)).all():
            session.delete(item)
        saved = session.exec(select(TripResult).where(TripResult.trip_id == trip_id)).first()
        if saved:
            session.delete(saved)
        session.delete(trip)
        session.commit()
