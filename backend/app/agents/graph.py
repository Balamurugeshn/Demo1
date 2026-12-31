from math import asin, cos, radians, sin, sqrt
from typing import Any, TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph

from app.services.model import generate_itinerary
from app.services.places import search_attractions, search_city
from app.services.routing import get_route
from app.services.weather import get_weather_forecast


class TravelState(TypedDict, total=False):
    request: dict[str, Any]
    weather: dict[str, Any]
    places: list[dict[str, Any]]
    routes: list[dict[str, Any]]
    intercity_route: dict[str, Any] | None
    itinerary: list[dict[str, Any]]
    budget: dict[str, Any]
    agent_status: dict[str, str]
    notes: list[str]


async def coordinator_agent(state: TravelState) -> dict[str, Any]:
    return {
        "agent_status": {"coordinator": "validated"},
        "notes": ["Coordinator validated the request and delegated planning tasks."],
    }


async def weather_agent(state: TravelState) -> dict[str, Any]:
    request = state["request"]
    try:
        weather = await get_weather_forecast(
            request["destination"], request["start_date"], request["end_date"]
        )
        return {"weather": weather, "agent_status": {**state["agent_status"], "weather": "completed"}}
    except Exception as exc:
        detail = getattr(exc, "detail", "Weather service unavailable")
        return {
            "weather": {"city": request["destination"], "forecast": [], "source": "Open-Meteo",
                        "unavailable_reason": str(detail)},
            "agent_status": {**state["agent_status"], "weather": "unavailable"},
            "notes": state.get("notes", []) + ["Weather unavailable; no forecast was fabricated."],
        }


def _unique_itinerary_places(itinerary: list[dict[str, Any]], places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_name = {place["name"]: place for place in places}
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for day in itinerary:
        for activity in day.get("activities", []):
            name = activity.get("place")
            if name in by_name and name not in seen:
                selected.append(by_name[name])
                seen.add(name)
    return selected


async def itinerary_agent(state: TravelState) -> dict[str, Any]:
    request = state["request"]
    places = await search_attractions(request["destination"])
    itinerary = generate_itinerary(
        request["destination"], request["start_date"].isoformat(),
        request["end_date"].isoformat(), request["travelers"], places, state.get("weather", {}),
    )

    selected_places = _unique_itinerary_places(itinerary, places)
    routes: list[dict[str, Any]] = []
    for first, second in zip(selected_places, selected_places[1:]):
        try:
            route = await get_route(
                (first["latitude"], first["longitude"]),
                (second["latitude"], second["longitude"]),
            )
            routes.append({"from": first["name"], "to": second["name"], **route})
        except HTTPException as exc:
            routes.append({
                "from": first["name"], "to": second["name"],
                "unavailable": True, "reason": str(exc.detail), "source": "OSRM",
            })

    intercity_route = None
    routing_status = "unavailable"
    notes = list(state.get("notes", []))
    try:
        origin = await search_city(request["origin"])
        destination = await search_city(request["destination"])
        route = await get_route(
            (origin["latitude"], origin["longitude"]),
            (destination["latitude"], destination["longitude"]),
        )
        intercity_route = {
            "from": request["origin"], "to": request["destination"], **route,
        }
        routing_status = "completed"
    except HTTPException as exc:
        notes.append(f"Intercity route unavailable: {exc.detail}")

    return {
        "places": places,
        "routes": routes,
        "intercity_route": intercity_route,
        "itinerary": itinerary,
        "agent_status": {
            **state["agent_status"],
            "itinerary": "completed",
            "routing": routing_status,
        },
        "notes": notes,
    }


async def budget_agent(state: TravelState) -> dict[str, Any]:
    request = state["request"]
    days = (request["end_date"] - request["start_date"]).days + 1
    people = request["travelers"]
    categories = {
        "food_estimate": 900 * people * days,
        "local_transport_estimate": 600 * people * days,
        "activities_estimate": 500 * people * days,
        "miscellaneous_estimate": 300 * people * days,
        "accommodation_estimate": 0,
    }
    total = sum(categories.values())
    return {
        "budget": {
            "currency": request["currency"], "estimated_total": total,
            "user_budget": request["budget"], "remaining_or_over_budget": request["budget"] - total,
            "within_budget": total <= request["budget"], "categories": categories,
            "assumptions": [
                "Illustrative estimates, not live prices or quotes.",
                "Accommodation is excluded; live hotel rates are not connected.",
                "Intercity fares are excluded; local transport only is estimated.",
            ],
        },
        "agent_status": {**state["agent_status"], "budget": "completed"},
    }


builder = StateGraph(TravelState)
builder.add_node("coordinator", coordinator_agent)
builder.add_node("weather", weather_agent)
builder.add_node("itinerary", itinerary_agent)
builder.add_node("budget", budget_agent)
builder.add_edge(START, "coordinator")
builder.add_edge("coordinator", "weather")
builder.add_edge("weather", "itinerary")
builder.add_edge("itinerary", "budget")
builder.add_edge("budget", END)
travel_graph = builder.compile()
