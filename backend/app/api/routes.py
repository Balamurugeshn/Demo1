from datetime import date, datetime, timedelta, timezone
import json
import asyncio
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.agents.graph import travel_graph
from app.database.engine import get_engine
from app.models import ChatConversation, Itinerary, Trip, TripResult
from app.schemas.trip import BudgetReviewContext, TripPlanRequest, TripPlanResponse
from app.schemas.weather import WeatherResponse
from app.services.places import search_attractions, search_city
from app.services.model import generate_coordinator_reply
from app.services.routing import get_route
from app.services.weather import get_weather_forecast

from app.api.auth import current_user, admin_user
from app.models.account import Account

router = APIRouter()
workflow_slots = asyncio.Semaphore(2)
chat_slots = asyncio.Semaphore(2)
logger = logging.getLogger(__name__)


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
    vehicle_mode: str = Query(default="car", pattern="^(car|motorcycle)$"),
) -> dict:
    route = await get_route((origin_lat, origin_lon), (destination_lat, destination_lon), vehicle_mode)
    return {"route": route}


# Only explicitly saved planning preferences are sent to model calls; identity
# and sensitive fields without opt-in never enter the model's profile context.
def traveler_profile(account: Account) -> dict[str, str]:
    saved = account.preferences or {}
    keys = ("language", "travel_style", "interests", "home_city", "companions",
            "transport", "budget_style", "pace", "accommodation", "food_preference")
    if saved.get("share_sensitive") == "yes":
        keys += ("allergies", "accessibility")
    return {key: saved[key][:500] for key in keys
            if isinstance(saved.get(key), str) and saved[key].strip()}


# Keep the complete retained transcript separate from the small model context.
MAX_CHAT_MESSAGES = 500


def visible_messages(items: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"role": item["role"], "content": item["content"]}
            for item in items if isinstance(item, dict)
            and item.get("role") in {"user", "assistant"} and isinstance(item.get("content"), str)]


def chat_title(items: list[dict[str, Any]]) -> str:
    first = next((item["content"] for item in visible_messages(items) if item["role"] == "user"), "")
    return " ".join(first.split())[:85] or "Travel conversation"


@router.get("/chat/conversations", tags=["Eden Chat"])
def list_conversations(account: Account = Depends(current_user), limit: int = Query(100, ge=1, le=100)):
    with Session(get_engine()) as session:
        rows = session.exec(select(ChatConversation).where(ChatConversation.user_id == account.id)
                            .order_by(ChatConversation.updated_at.desc()).limit(limit)).all()
        return [{"id": str(row.id), "title": chat_title(row.messages),
                 "updated_at": row.updated_at.isoformat()} for row in rows]


@router.get("/chat/conversations/{conversation_id}", tags=["Eden Chat"])
def conversation_detail(conversation_id: UUID, account: Account = Depends(current_user)):
    with Session(get_engine()) as session:
        row = session.get(ChatConversation, conversation_id)
        if row is None or row.user_id != account.id:
            raise HTTPException(status_code=404, detail="Chat conversation not found.")
        latest_plan = next((item for item in reversed(row.messages)
                            if isinstance(item, dict) and item.get("plan_id")), {})
        last_reply = next((item for item in reversed(row.messages)
                           if isinstance(item, dict) and item.get("role") == "assistant"), {})
        return {"id": str(row.id), "messages": visible_messages(row.messages),
                "suggestions": last_reply.get("suggestions", []),
                "plan_id": latest_plan.get("plan_id"),
                "plan_request": latest_plan.get("plan_request")}


@router.post("/chat/coordinator", tags=["Eden Chat"])
def coordinator_chat(payload: dict[str, Any], account: Account = Depends(current_user)) -> dict[str, Any]:
    raw_messages = payload.get("messages", [])
    if not isinstance(raw_messages, list) or not raw_messages:
        raise HTTPException(status_code=422, detail="At least one chat message is required.")

    history = [
        {"role": str(item.get("role", "user")), "content": str(item.get("content", ""))[:5000]}
        for item in raw_messages[-24:]
        if isinstance(item, dict) and item.get("role") in {"user", "assistant"}
    ]
    if not history or history[-1]["role"] != "user":
        raise HTTPException(status_code=422, detail="The latest chat message must be from the user.")

    conversation_id = payload.get("conversation_id")
    conversation_uuid: UUID | None = None
    if conversation_id:
        try:
            conversation_uuid = UUID(str(conversation_id))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid conversation_id.") from exc

    review = None
    if payload.get("budget_review") is not None:
        try:
            review = BudgetReviewContext.model_validate(payload["budget_review"]).model_dump(mode="json")
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid previous budget estimate.") from exc
        allowed_categories = {"food_estimate", "fuel_estimate", "activities_estimate", "miscellaneous_estimate", "accommodation_estimate"}
        review["categories"] = {key: value for key, value in review["categories"].items()
                                if key in allowed_categories and 0 <= value <= 1_000_000_000}

    with Session(get_engine()) as session:
        saved = session.get(ChatConversation, conversation_uuid) if conversation_uuid else None
        if conversation_uuid and (saved is None or saved.user_id != account.id):
            raise HTTPException(status_code=404, detail="Chat conversation not found.")
        context: dict[str, Any] = {}
        transcript: list[dict[str, Any]] = history
        if saved is not None:
            # The database copy is authoritative; only append the newest user turn from the client.
            previous = saved.messages
            latest = history[-1]
            context = next((item["trip_context"] for item in reversed(previous)
                            if isinstance(item, dict) and item.get("role") == "assistant"
                            and isinstance(item.get("trip_context"), dict)), {})
            transcript = list(previous) + [latest]
            history = visible_messages(transcript)[-24:]
        decision = generate_coordinator_reply(history, context=context, budget_review=review,
                                              traveler_profile=traveler_profile(account))
        persisted_history = (transcript + [{"role": "assistant", "content": decision["reply"],
                                             "suggestions": decision.get("suggestions", []),
                                             "trip_context": decision["context"]}])[-MAX_CHAT_MESSAGES:]
        if saved is None:
            saved = ChatConversation(messages=persisted_history, user_id=account.id)
            session.add(saved)
        else:
            saved.messages = persisted_history
            saved.updated_at = datetime.now(timezone.utc)
        session.add(saved)
        session.commit()
        session.refresh(saved)
        return {
            "conversation_id": str(saved.id),
            "reply": decision["reply"],
            "suggestions": decision.get("suggestions", []),
            "trip_request": decision.get("trip_request"),
        }


def public_destination_research(research: dict[str, Any], account: Account) -> dict[str, Any]:
    """Keep research diagnostics for administrators; travelers receive sources, not search logs."""
    if account.role == "admin":
        return research
    visible = dict(research)
    web = research.get("web_research")
    if isinstance(web, dict):
        visible["web_research"] = {key: web[key] for key in ("status", "checked_on", "sources") if key in web}
    return visible


def saved_plan_for_user(plan: dict[str, Any], account: Account) -> dict[str, Any]:
    visible = {key: value for key, value in plan.items() if key != "agent_status"}
    if isinstance(visible.get("destination_research"), dict):
        visible["destination_research"] = public_destination_research(visible["destination_research"], account)
    return visible


@router.post("/trips/plan", response_model=TripPlanResponse, tags=["Trips"])
async def create_trip_plan(payload: TripPlanRequest, account: Account = Depends(current_user)) -> TripPlanResponse:
    async with workflow_slots:
        state = await travel_graph.ainvoke({
        "request": payload.model_dump(),
        "traveler_profile": traveler_profile(account),
        "agent_status": {},
        "notes": [],
    })
    try:
        with Session(get_engine()) as session:
            trip = Trip(
                user_id=account.id,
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
                    "destination_research": state.get("destination_research", {}),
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
        vehicle_mode=payload.vehicle_mode,
        weather=state.get("weather", {}),
        places=state.get("places", []),
        routes=state.get("routes", []),
        intercity_route=state.get("intercity_route"),
        destination_research=public_destination_research(state.get("destination_research", {}), account),
        itinerary=state.get("itinerary", []),
        budget=state.get("budget", {}),
        agent_status=state.get("agent_status", {}) if account.role == "admin" else {},
        notes=state.get("notes", []),
    )


@router.get("/trips", tags=["Trips"])
def list_trips(account: Account = Depends(current_user)) -> list[dict]:
    with Session(get_engine()) as session:
        trips = session.exec(select(Trip).where(Trip.user_id == account.id).order_by(Trip.created_at.desc())).all()
        return [trip.model_dump(mode="json") for trip in trips]


@router.get("/trips/{trip_id}", tags=["Trips"])
def get_trip(trip_id: UUID, account: Account = Depends(current_user)) -> dict:
    with Session(get_engine()) as session:
        trip = session.get(Trip, trip_id)
        if trip is None or trip.user_id != account.id:
            raise HTTPException(status_code=404, detail="Trip not found.")
        itineraries = session.exec(
            select(Itinerary).where(Itinerary.trip_id == trip_id).order_by(Itinerary.day_number)
        ).all()
        saved = session.exec(select(TripResult).where(TripResult.trip_id == trip_id)).first()
        return {
            "trip": trip.model_dump(mode="json"),
            "itineraries": [item.model_dump(mode="json") for item in itineraries],
            "result": ({**saved.model_dump(mode="json"), "final_plan": saved_plan_for_user(saved.final_plan, account)} if saved else None),
        }


@router.delete("/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Trips"])
def delete_trip(trip_id: UUID, account: Account = Depends(current_user)) -> None:
    with Session(get_engine()) as session:
        trip = session.get(Trip, trip_id)
        if trip is None or trip.user_id != account.id:
            raise HTTPException(status_code=404, detail="Trip not found.")
        for item in session.exec(select(Itinerary).where(Itinerary.trip_id == trip_id)).all():
            session.delete(item)
        saved = session.exec(select(TripResult).where(TripResult.trip_id == trip_id)).first()
        if saved:
            session.delete(saved)
        session.delete(trip)
        session.commit()



@router.post("/trips/plan/stream", tags=["Trips"])
async def create_trip_plan_stream(payload: TripPlanRequest, account: Account = Depends(current_user),
                                  conversation_id: UUID | None = None) -> StreamingResponse:
    if conversation_id is not None:
        with Session(get_engine()) as session:
            conversation = session.get(ChatConversation, conversation_id)
            if conversation is None or conversation.user_id != account.id:
                raise HTTPException(status_code=404, detail="Chat conversation not found.")
    labels = {
        "coordinator": "Coordinator Agent",
        "weather": "Weather Agent",
        "destination": "Destination Research Agent",
        "itinerary": "Places & Itinerary Agent",
        "budget": "Budget Agent",
    }

    async def event_stream():
        state: dict[str, Any] = {"request": payload.model_dump(), "traveler_profile": traveler_profile(account), "agent_status": {}, "notes": []}
        order = ["coordinator", "weather", "destination", "itinerary", "budget"]
        try:
            yield "event: progress\ndata: " + json.dumps({"agent": "coordinator", "label": labels["coordinator"], "status": "running"}) + "\n\n"
            async for update in travel_graph.astream(state, stream_mode="updates"):
                for node, values in update.items():
                    state.update(values)
                    state["agent_status"] = values.get("agent_status", state.get("agent_status", {}))
                    if node in order:
                        summaries = {
                            "coordinator": "Validated the trip request and delegated the planning tasks.",
                            "weather": f"Weather service returned {len(state.get('weather', {}).get('forecast', []))} forecast entries for {payload.destination}." if state.get("weather", {}).get("forecast") else "Weather service returned no forecast; the workflow will continue without inventing weather data.",
                            "destination": "Live attraction research is temporarily unavailable. I’ll continue with a partial plan, without inventing places or prices. 🌿" if state.get("destination_research", {}).get("status") == "unavailable" else f"Destination research found {state.get('destination_research', {}).get('places_found', 0)} attraction listings and {state.get('destination_research', {}).get('places_with_fee_information', 0)} with fee information; {len(state.get('destination_research', {}).get('route_stops', []))} along-route candidates. Web research: {state.get('destination_research', {}).get('web_research', {}).get('status', 'disabled')}.",
                            "itinerary": f"Places service returned {len(state.get('places', []))} places and the itinerary service prepared {len(state.get('itinerary', []))} day entries.",
                            "budget": f"Budget estimate calculated: {state.get('budget', {}).get('estimated_total', 'unavailable')} {payload.currency}, with an itemised explanation.",
                        }
                        yield "event: progress\ndata: " + json.dumps({"agent": node, "label": labels[node], "status": state.get("agent_status", {}).get(node, "completed")}) + "\n\n"
                        yield "event: message\ndata: " + json.dumps({"from": labels[node], "to": "Coordinator Agent" if node != "coordinator" else "Agent team", "kind": "response" if node != "coordinator" else "delegation", "content": summaries[node]}) + "\n\n"
                        next_index = order.index(node) + 1
                        if next_index < len(order):
                            next_node = order[next_index]
                            requests = {
                                "weather": f"Retrieve the forecast for {payload.destination} between {payload.start_date} and {payload.end_date}.",
                                "destination": f"Research {payload.destination} and the road from {payload.origin}: find attractions near the actual route, available entry fees and opening hours. Share grounded web research if enabled; never invent prices.",
                                "itinerary": f"Use the researched destination places to prepare a day-by-day itinerary for {payload.destination}.",
                                "budget": f"Use actual route distances and destination research to estimate costs for {payload.travelers} traveler(s) within {payload.budget} {payload.currency}. Honor explicit whole-trip allowances: {payload.budget_preferences.model_dump(exclude_none=True)}. Calculate outbound and return fuel using distance, mileage and price per litre. Use labeled distance fallbacks when routing fails; never represent missing fuel as free. Explain every calculation and identify unknown prices.",
                            }
                            yield "event: message\ndata: " + json.dumps({"from": "Coordinator Agent", "to": labels[next_node], "kind": "request", "content": requests[next_node]}) + "\n\n"
                            yield "event: progress\ndata: " + json.dumps({"agent": next_node, "label": labels[next_node], "status": "running"}) + "\n\n"
            # Persist the same result shape as the regular planning endpoint.
            with Session(get_engine()) as session:
                trip = Trip(
                user_id=account.id,
                    origin=payload.origin, destination=payload.destination,
                    start_date=payload.start_date, end_date=payload.end_date,
                    travelers=payload.travelers, budget=payload.budget, currency=payload.currency,
                )
                session.add(trip)
                session.flush()
                for day in state.get("itinerary", []):
                    session.add(Itinerary(trip_id=trip.id, day_number=day["day_number"], activities=day.get("activities", [])))
                session.add(TripResult(
                    trip_id=trip.id, weather_data=state.get("weather", {}),
                    budget_data=state.get("budget", {}),
                    final_plan={"places": state.get("places", []), "routes": state.get("routes", []),
                                "intercity_route": state.get("intercity_route"), "destination_research": state.get("destination_research", {}), "itinerary": state.get("itinerary", []),
                                "agent_status": state.get("agent_status", {}), "notes": state.get("notes", []),
                                "vehicle_mode": payload.vehicle_mode},
                ))
                if conversation_id is not None:
                    conversation = session.get(ChatConversation, conversation_id)
                    if conversation is not None and conversation.user_id == account.id:
                        conversation.messages = (list(conversation.messages) + [{
                            "role": "assistant",
                            "content": "Your travel plan is ready! I’ve brought the team’s findings together. Have a look at your journey ✨",
                            "plan_id": str(trip.id),
                            "plan_request": payload.model_dump(mode="json"),
                        }])[-MAX_CHAT_MESSAGES:]
                        conversation.updated_at = datetime.now(timezone.utc)
                        session.add(conversation)
                session.commit()
                trip_id = str(trip.id)
            result = TripPlanResponse(
                trip_id=trip_id, origin=payload.origin, destination=payload.destination,
                start_date=payload.start_date, end_date=payload.end_date, travelers=payload.travelers,
                currency=payload.currency, vehicle_mode=payload.vehicle_mode,
                weather=state.get("weather", {}), places=state.get("places", []), routes=state.get("routes", []),
                intercity_route=state.get("intercity_route"), destination_research=public_destination_research(state.get("destination_research", {}), account), itinerary=state.get("itinerary", []),
                budget=state.get("budget", {}), agent_status=state.get("agent_status", {}) if account.role == "admin" else {},
                notes=state.get("notes", []),
            )
            yield "event: result\ndata: " + result.model_dump_json() + "\n\n"
            yield "event: complete\ndata: {}\n\n"
        except HTTPException as exc:
            logger.warning("Trip planning stream failed: HTTP %s (%s)", exc.status_code, exc.detail)
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            yield "event: error\ndata: " + json.dumps({
                "status": exc.status_code,
                "code": detail.get("code", "planning_error"),
                "message": detail.get("message", "Eden couldn't finish this plan. Please try again."),
            }) + "\n\n"
        except Exception:
            # Avoid returning internal exception text (possibly containing sensitive details).
            logger.exception("Trip planning stream failed unexpectedly")
            yield "event: error\ndata: " + json.dumps({"message": "Eden couldn’t finish this plan. Please try again shortly."}) + "\n\n"

    async def limited_stream():
        yield "event: queued\ndata: {}\n\n"
        async with workflow_slots:
            async for event in event_stream():
                if account.role == "admin" or not event.startswith(("event: progress", "event: message")):
                    yield event
                else:
                    yield "event: planning\ndata: {}\n\n"

    return StreamingResponse(limited_stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/admin/trips", tags=["Admin"])
def admin_trips(account: Account = Depends(admin_user), limit: int = Query(50, ge=1, le=100)):
    with Session(get_engine()) as session:
        rows = session.exec(select(Trip, Account, TripResult).join(Account, Trip.user_id == Account.id).outerjoin(TripResult, TripResult.trip_id == Trip.id).order_by(Trip.created_at.desc()).limit(limit)).all()
        return [{"trip": trip.model_dump(mode="json"), "user": {"id": str(owner.id), "name": owner.name}, "budget": result.budget_data if result else {}, "agent_status": result.final_plan.get("agent_status", {}) if result else {}} for trip, owner, result in rows]
