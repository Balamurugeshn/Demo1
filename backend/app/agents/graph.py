from typing import Any, TypedDict
import logging

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph

from app.services.model import generate_itinerary
from app.services.places import search_attractions, search_city
from app.services.routing import get_route
from app.services.weather import get_weather_forecast


logger = logging.getLogger(__name__)


class TravelState(TypedDict, total=False):
    request: dict[str, Any]
    weather: dict[str, Any]
    places: list[dict[str, Any]]
    destination_research: dict[str, Any]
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


async def destination_research_agent(state: TravelState) -> dict[str, Any]:
    """Research destination attractions and expose sourced visitor-cost clues."""
    request = state["request"]
    notes = list(state.get("notes", []))
    unavailable = False
    try:
        places = await search_attractions(request["destination"])
    except HTTPException as exc:
        if exc.status_code not in {404, 502, 503, 504}:
            raise
        logger.warning("Destination research unavailable: HTTP %s (%s)", exc.status_code, exc.detail)
        places = []
        unavailable = True
        notes.append("Live attraction research is unavailable. Eden will continue with a partial plan; attraction names, ticket prices and opening hours have not been verified.")
    if not places and not unavailable:
        notes.append("No named attractions were returned by the destination search. This does not mean there are no attractions.")
    fee_known = [place for place in places if place.get("fee") not in (None, "", "no", "0")]
    free_places = [place for place in places if str(place.get("fee", "")).casefold() == "no"]
    research = {
        "destination": request["destination"],
        "status": "unavailable" if unavailable else "completed",
        "places_found": len(places),
        "places": places,
        "places_with_fee_information": len(fee_known),
        "explicitly_free_places": len(free_places),
        "paid_fee_details": [
            {"name": place["name"], "fee": place.get("fee"), "charge": place.get("charge"), "source": place.get("source", "OpenStreetMap")}
            for place in fee_known
        ],
        "limitations": [
            "Attraction listings and fee tags come from OpenStreetMap and may be incomplete or outdated.",
            "No ticket amount is assumed when a verified numeric fee is unavailable.",
        ],
    }
    return {
        "places": places,
        "destination_research": research,
        "agent_status": {**state.get("agent_status", {}), "destination": "unavailable" if unavailable else "completed"},
        "notes": notes,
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
    places = state.get("places", [])
    if places:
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
    else:
        # No verified locations: preserve the dates without asking Gemini to invent activities.
        language = request.get("response_language", "English")
        theme = {
            "Tamil": "பார்வையிடும் இடங்கள் இன்னும் உறுதிப்படுத்தப்படவில்லை",
            "Tanglish": "Visit panna vendiya places innum confirm aagala",
        }.get(language, "Attractions not yet verified")
        days = (request["end_date"] - request["start_date"]).days + 1
        itinerary = [{"day_number": day, "theme": theme, "activities": []}
                     for day in range(1, min(days, 31) + 1)]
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
    if not places and (request["end_date"] - request["start_date"]).days + 1 > 31:
        notes.append("Only the first 31 days of the unverified itinerary are shown.")
    try:
        origin = await search_city(request["origin"])
        destination = await search_city(request["destination"])
        route = await get_route((origin["latitude"], origin["longitude"]), (destination["latitude"], destination["longitude"]), mode)
        intercity_route = {"from": request["origin"], "to": request["destination"], **route}
        routing_status = "completed"
    except HTTPException as exc:
        notes.append(f"Intercity route unavailable: {exc.detail}")
    return {"routes": routes, "intercity_route": intercity_route, "itinerary": itinerary, "agent_status": {**state["agent_status"], "itinerary": "completed", "routing": routing_status}, "notes": notes}


async def budget_agent(state: TravelState) -> dict[str, Any]:
    """Build an explainable estimate from route, traveller, duration and researched destination data."""
    request = state["request"]
    days = max(1, (request["end_date"] - request["start_date"]).days + 1)
    people = max(1, int(request.get("travelers", 1)))
    vehicle_mode = request.get("vehicle_mode", "car")
    currency = request.get("currency", "INR").upper()

    intercity = state.get("intercity_route") or {}
    one_way_km = max(0.0, float(intercity.get("distance_km") or 0))
    local_km = sum(
        max(0.0, float(route.get("distance_km") or 0))
        for route in state.get("routes", [])
        if isinstance(route, dict) and not route.get("unavailable")
    )
    estimated_distance_km = (one_way_km * 2) + local_km

    preferences = request.get("budget_preferences") or {}
    food_override = preferences.get("food_total")
    miscellaneous_override = preferences.get("miscellaneous_total")
    food_total = round(food_override, 2) if food_override is not None else 350 * people * days
    miscellaneous_total = round(miscellaneous_override, 2) if miscellaneous_override is not None else 100 * people * days
    money_prefix = "₹" if currency == "INR" else f"{currency} "
    food_explanation = (
        f"{money_prefix}{food_total:g} total for the whole trip, as requested by you. This is your allowance, not a verified meal price."
        if food_override is not None else f"₹350 × {people} traveller(s) × {days} day(s), an indicative meal allowance."
    )
    miscellaneous_explanation = (
        f"{money_prefix}{miscellaneous_total:g} total for the whole trip, as requested by you."
        if miscellaneous_override is not None else f"₹100 × {people} traveller(s) × {days} day(s) for small incidental expenses."
    )
    categories: dict[str, float | int] = {
        "food_estimate": food_total,
        "fuel_estimate": 0,
        "activities_estimate": 0,
        "miscellaneous_estimate": miscellaneous_total,
        "accommodation_estimate": 0,
    }
    breakdown = [
        {"category": "Food", "amount": categories["food_estimate"], "explanation": food_explanation},
        {"category": "Fuel", "amount": 0, "explanation": "Waiting for a verified route distance; fuel is not guessed."},
        {"category": "Activities and entry fees", "amount": 0, "explanation": "Only verified numeric attraction fees can be included. Unknown prices are excluded, not invented."},
        {"category": "Miscellaneous", "amount": categories["miscellaneous_estimate"], "explanation": miscellaneous_explanation},
        {"category": "Accommodation", "amount": 0, "explanation": "Excluded unless accommodation is requested and researched."},
    ]
    assumptions = [
        "Estimates are indicative planning figures, not live prices or confirmed quotes.",
        food_explanation,
        miscellaneous_explanation,
        "Accommodation is excluded; add it separately for overnight trips.",
    ]

    if currency == "INR" and estimated_distance_km > 0:
        mileage_kmpl = 40 if vehicle_mode == "motorcycle" else 12
        assumed_fuel_price = 105
        fuel_litres = estimated_distance_km / mileage_kmpl
        fuel_cost = round(fuel_litres * assumed_fuel_price)
        categories["fuel_estimate"] = fuel_cost
        breakdown[1] = {"category": "Fuel", "amount": fuel_cost, "explanation": f"{estimated_distance_km:.1f} km total ÷ {mileage_kmpl} km/L assumed {vehicle_mode} mileage × ₹{assumed_fuel_price}/L indicative fuel price."}
        assumptions.append(f"Fuel calculation: {estimated_distance_km:.1f} km ÷ {mileage_kmpl} km/L × ₹{assumed_fuel_price}/L.")
    elif currency == "INR":
        assumptions.append("Route distance unavailable, so fuel cost is excluded until routing succeeds.")
    else:
        assumptions.append("Fuel pricing is not estimated for this currency; no INR fuel rate has been applied.")

    research = state.get("destination_research", {})
    if research.get("status") == "unavailable":
        assumptions.append("Attraction research was unavailable. Ticket costs and unverified local travel are excluded; the total is a partial estimate, not a confirmed budget.")
    elif research:
        assumptions.append(f"Destination research found {research.get('places_found', 0)} attraction listings; fee data is available for {research.get('places_with_fee_information', 0)}. Ticket amounts are excluded unless numeric and verified.")
    if not intercity:
        assumptions.append("Origin-to-destination routing was unavailable; the estimate excludes that travel leg.")
    if not state.get("routes"):
        assumptions.append("No verified local itinerary route distances were available.")

    total = round(sum(float(value) for value in categories.values()), 2)
    user_budget = float(request["budget"])
    return {
        "budget": {
            "currency": currency,
            "estimated_total": total,
            "user_budget": user_budget,
            "budget_preferences": preferences,
            "remaining_or_over_budget": round(user_budget - total, 2),
            "within_budget": total <= user_budget,
            "estimated_distance_km": round(estimated_distance_km, 2),
            "vehicle_mode": vehicle_mode,
            "categories": categories,
            "breakdown": breakdown,
            "assumptions": assumptions,
            "destination_research_summary": {
                "status": research.get("status", "unavailable"),
                "places_found": research.get("places_found", 0),
                "places_with_fee_information": research.get("places_with_fee_information", 0),
                "explicitly_free_places": research.get("explicitly_free_places", 0),
            },
        },
        "agent_status": {**state.get("agent_status", {}), "budget": "completed"},
    }


builder = StateGraph(TravelState)
builder.add_node("coordinator", coordinator_agent)
builder.add_node("weather", weather_agent)
builder.add_node("destination", destination_research_agent)
builder.add_node("itinerary", itinerary_agent)
builder.add_node("budget", budget_agent)
builder.add_edge(START, "coordinator")
builder.add_edge("coordinator", "weather")
builder.add_edge("weather", "destination")
builder.add_edge("destination", "itinerary")
builder.add_edge("itinerary", "budget")
builder.add_edge("budget", END)
travel_graph = builder.compile()
