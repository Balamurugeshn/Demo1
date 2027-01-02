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
    return {"agent_status": {"coordinator": "completed"}, "notes": ["Coordinator validated the request and delegated planning tasks."]}


async def weather_agent(state: TravelState) -> dict[str, Any]:
    request = state["request"]
    try:
        weather = await get_weather_forecast(request["destination"], request["start_date"], request["end_date"])
        return {"weather": weather, "agent_status": {**state["agent_status"], "weather": "completed"}}
    except HTTPException as exc:
        return {
            "weather": {"city": request["destination"], "forecast": [], "source": "Open-Meteo", "unavailable_reason": str(exc.detail)},
            "agent_status": {**state["agent_status"], "weather": "unavailable"},
            "notes": state.get("notes", []) + ["Weather unavailable; no forecast was fabricated."],
        }


def _unique_itinerary_places(itinerary: list[dict[str, Any]], places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_name = {place["name"].casefold(): place for place in places}
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for day in itinerary:
        for activity in day.get("activities", []):
            name = str(activity.get("place", "")).casefold()
            if name in by_name and name not in seen:
                selected.append(by_name[name])
                seen.add(name)
    return selected


async def itinerary_agent(state: TravelState) -> dict[str, Any]:
    request = state["request"]
    mode = request.get("vehicle_mode", "car")
    places = await search_attractions(request["destination"])
    itinerary = generate_itinerary(
        request["destination"],
        request["start_date"].isoformat(),
        request["end_date"].isoformat(),
        request["travelers"],
        places,
        state.get("weather", {}),
        request.get("travel_group"),
        request.get("trip_vibe"),
        request.get("response_language", "English"),
    )
    selected = _unique_itinerary_places(itinerary, places)
    routes: list[dict[str, Any]] = []
    for first, second in zip(selected, selected[1:]):
        try:
            route = await get_route((first["latitude"], first["longitude"]), (second["latitude"], second["longitude"]), mode)
            routes.append({"from": first["name"], "to": second["name"], **route})
        except HTTPException as exc:
            routes.append({"from": first["name"], "to": second["name"], "unavailable": True, "reason": str(exc.detail), "mode": mode})
    intercity_route = None
    routing_status = "unavailable"
    notes = list(state.get("notes", []))
    try:
        origin = await search_city(request["origin"])
        destination = await search_city(request["destination"])
        route = await get_route((origin["latitude"], origin["longitude"]), (destination["latitude"], destination["longitude"]), mode)
        intercity_route = {"from": request["origin"], "to": request["destination"], **route}
        routing_status = "completed"
    except HTTPException as exc:
        notes.append(f"Intercity route unavailable: {exc.detail}")
    return {"places": places, "routes": routes, "intercity_route": intercity_route, "itinerary": itinerary, "agent_status": {**state["agent_status"], "itinerary": "completed", "routing": routing_status}, "notes": notes}


async def budget_agent(state: TravelState) -> dict[str, Any]:
    """Estimate trip costs from traveller count, duration, route distance and vehicle type.

    Prices are indicative INR assumptions, not live fuel, ticket or restaurant quotes.
    """
    request = state["request"]
    days = max(1, (request["end_date"] - request["start_date"]).days + 1)
    people = max(1, int(request.get("travelers", 1)))
    vehicle_mode = request.get("vehicle_mode", "car")
    currency = request.get("currency", "INR").upper()

    # Use actual routing results when available. The origin-to-destination leg is
    # treated as a return journey; itinerary legs are added as local travel.
    intercity = state.get("intercity_route") or {}
    one_way_km = max(0.0, float(intercity.get("distance_km") or 0))
    local_km = sum(
        max(0.0, float(route.get("distance_km") or 0))
        for route in state.get("routes", [])
        if isinstance(route, dict) and not route.get("unavailable")
    )
    estimated_distance_km = (one_way_km * 2) + local_km

    categories: dict[str, float | int] = {
        "food_estimate": 350 * people * days,
        "fuel_estimate": 0,
        "activities_estimate": 0,
        "miscellaneous_estimate": 100 * people * days,
        "accommodation_estimate": 0,
    }
    assumptions = [
        "Estimates are indicative planning figures, not live prices or confirmed quotes.",
        "Food allowance assumes a modest ₹350 per person per day.",
        "Paid attraction tickets are excluded because verified entry prices are not available.",
        "Accommodation is excluded; add it separately for overnight trips.",
    ]

    if currency == "INR" and estimated_distance_km > 0:
        mileage_kmpl = 40 if vehicle_mode == "motorcycle" else 12
        assumed_fuel_price = 105  # indicative ₹/litre; not a live petrol price
        fuel_litres = estimated_distance_km / mileage_kmpl
        categories["fuel_estimate"] = round(fuel_litres * assumed_fuel_price)
        assumptions.append(
            f"Fuel uses {estimated_distance_km:.1f} km estimated total distance, "
            f"{mileage_kmpl} km/L assumed {vehicle_mode} mileage and ₹{assumed_fuel_price}/L "
            "indicative fuel price."
        )
    elif currency == "INR":
        assumptions.append(
            "A route distance was unavailable, so fuel cost is not guessed; check the route before travelling."
        )
    else:
        assumptions.append(
            "Fuel pricing is not estimated for this currency yet; no INR fuel rate has been applied."
        )

    if not intercity:
        assumptions.append("Origin-to-destination routing was unavailable; the estimate excludes that travel leg.")
    if not state.get("routes"):
        assumptions.append("No verified local itinerary route distances were available.")

    total = int(sum(float(value) for value in categories.values()))
    user_budget = float(request["budget"])
    return {
        "budget": {
            "currency": currency,
            "estimated_total": total,
            "user_budget": user_budget,
            "remaining_or_over_budget": round(user_budget - total, 2),
            "within_budget": total <= user_budget,
            "estimated_distance_km": round(estimated_distance_km, 2),
            "vehicle_mode": vehicle_mode,
            "categories": categories,
            "assumptions": assumptions,
        },
        "agent_status": {**state.get("agent_status", {}), "budget": "completed"},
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
