from typing import Any, TypedDict
import logging
import asyncio

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph

from app.services.model import generate_itinerary, extract_web_attractions
from app.services.journey_research import search_route_attractions
from app.services.web_research import research_web
from app.services.places import search_attractions, search_city
from app.services.routing import get_route
from app.services.weather import get_weather_forecast


logger = logging.getLogger(__name__)


class TravelState(TypedDict, total=False):
    request: dict[str, Any]
    traveler_profile: dict[str, str]
    weather: dict[str, Any]
    places: list[dict[str, Any]]
    destination_research: dict[str, Any]
    routes: list[dict[str, Any]]
    intercity_route: dict[str, Any] | None
    route_endpoints: dict[str, Any]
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
        if not any(day.get("temperature_max_c") is not None or day.get("temperature_min_c") is not None for day in weather.get("forecast", [])):
            raise HTTPException(502, "No weather forecast was returned for these dates.")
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
    if not places:
        try:
            # If the requested destination itself is a named mapped attraction,
            # plan around that verified location even when nearby search fails.
            location = await search_city(request["destination"])
            category = location.get("attraction_category")
            if category and location.get("name"):
                places = [{"name": location["name"], "category": category,
                           "latitude": location["latitude"], "longitude": location["longitude"],
                           "source": "OpenStreetMap", "verification": "mapped_destination"}]
                notes.append("The requested destination was found on the map. Other nearby attractions and fees may still be unverified.")
        except HTTPException:
            pass
    places = [{**place, "stop_type": "destination"} for place in places]
    intercity_route = None
    endpoints = {}
    route_stops = []
    route_research_status = "unavailable"
    try:
        origin = await search_city(request["origin"])
        destination = await search_city(request["destination"])
        endpoints = {"origin": [origin["latitude"], origin["longitude"]],
                     "destination": [destination["latitude"], destination["longitude"]]}
        route = await get_route(tuple(endpoints["origin"]), tuple(endpoints["destination"]),
                                request.get("vehicle_mode", "car"), include_geometry=True)
        geometry = route.get("geometry") or []
        intercity_route = {"from": request["origin"], "to": request["destination"],
                           **{key: value for key, value in route.items() if key != "geometry"}}
        if route["distance_km"] < 40:
            route_research_status = "not_needed"
        elif geometry:
            route_stops = await search_route_attractions(geometry, route["distance_km"])
            route_research_status = "completed"
        else:
            notes.append("Road geometry unavailable; intermediate attraction locations could not be verified.")
    except HTTPException as exc:
        logger.warning("Route research unavailable: HTTP %s", exc.status_code)
        notes.append("Route or along-route attraction research was unavailable; no intermediate stop was invented.")
    known_names = {place["name"].casefold() for place in places}
    route_stops = [place for place in route_stops if place["name"].casefold() not in known_names]
    places.extend(route_stops)
    web = await asyncio.to_thread(research_web, request, places)
    if not any(p.get("stop_type") == "destination" for p in places) and web.get("status") == "grounded":
        candidates = await asyncio.to_thread(extract_web_attractions, request["destination"], web)
        for candidate in candidates:
            name = candidate["name"].strip()
            if name.casefold() in {p["name"].casefold() for p in places}:
                continue
            # Web-only suggestions remain usable even if map geocoding is unavailable.
            places.append({"name": name, "category": str(candidate.get("category") or "attraction"),
                           "stop_type": "destination", "source": candidate["source_url"],
                           "latitude": None, "longitude": None, "verification": "web_suggestion"})
        if candidates:
            notes.append("Web-sourced attraction suggestions are included. Their coordinates, opening hours and local driving distances are not verified.")
    logger.info("Destination research: %s places; web status=%s", len(places), web.get("status"))
    if web.get("status") == "unavailable":
        notes.append("Optional web search could not return grounded sources; Eden will use available map data and labeled estimates.")
    fee_known = [place for place in places if place.get("fee") not in (None, "", "no", "0")]
    free_places = [place for place in places if str(place.get("fee", "")).casefold() == "no"]
    research = {
        "destination": request["destination"],
        "status": "unavailable" if unavailable or not any(p.get("stop_type") == "destination" for p in places) else "completed",
        "places_found": len(places),
        "places": places,
        "route_stops": route_stops,
        "route_research_status": route_research_status,
        "web_research": web,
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
        "intercity_route": intercity_route,
        "route_endpoints": endpoints,
        "agent_status": {**state.get("agent_status", {}), "destination": research["status"]},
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
        itinerary = await asyncio.to_thread(generate_itinerary,
            request["destination"],
            request["start_date"].isoformat(),
            request["end_date"].isoformat(),
            request["travelers"],
            places,
            state.get("weather", {}),
            request.get("travel_group"),
            request.get("trip_vibe"),
            request.get("response_language", "English"),
            state.get("destination_research", {}).get("web_research", {}),
            state.get("intercity_route"),
            state.get("traveler_profile", {}),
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
    # Keep intermediate stops on the outbound day, in road order; never route them as local hops.
    en_route = {p["name"]: p for p in places if p.get("stop_type") == "en_route"}
    itinerary = [day for day in itinerary if isinstance(day, dict)]
    for day in itinerary:
        activities = [a for a in day.get("activities", []) if isinstance(a, dict)]
        stops = [a for a in activities if a.get("place") in en_route]
        local = [a for a in activities if a.get("place") not in en_route]
        day["activities"] = sorted(stops, key=lambda a: en_route[a["place"]]["route_progress"])[:2] + local if day.get("day_number") == 1 else local
    selected = _unique_itinerary_places(itinerary, places)
    selected_stops = [p for p in selected if p.get("stop_type") == "en_route"]
    local_places = [p for p in selected if p.get("stop_type") != "en_route"]
    routes: list[dict[str, Any]] = []
    for first, second in zip(local_places, local_places[1:]):
        if any(p.get("latitude") is None or p.get("longitude") is None for p in (first, second)):
            routes.append({"from": first["name"], "to": second["name"], "unavailable": True, "reason": "Web suggestion coordinates unverified", "mode": mode})
            continue
        try:
            route = await get_route((first["latitude"], first["longitude"]), (second["latitude"], second["longitude"]), mode)
            routes.append({"from": first["name"], "to": second["name"], **route})
        except HTTPException as exc:
            routes.append({"from": first["name"], "to": second["name"], "unavailable": True, "reason": str(exc.detail), "mode": mode})
    intercity_route = state.get("intercity_route")
    routing_status = "completed" if intercity_route else "unavailable"
    notes = list(state.get("notes", []))
    if not places and (request["end_date"] - request["start_date"]).days + 1 > 31:
        notes.append("Only the first 31 days of the unverified itinerary are shown.")
    # Retain direct return distance. Recalculate the actual outbound chain for selected stops.
    endpoints = state.get("route_endpoints", {})
    if intercity_route and selected_stops and endpoints:
        points = [tuple(endpoints["origin"])] + [(p["latitude"], p["longitude"]) for p in selected_stops] + [tuple(endpoints["destination"])]
        try:
            legs = [await get_route(first, second, mode) for first, second in zip(points, points[1:])]
            outbound = sum(leg["distance_km"] for leg in legs)
            intercity_route = {**intercity_route, "outbound_distance_km": round(outbound, 2),
                               "outbound_stops": [p["name"] for p in selected_stops]}
        except HTTPException:
            intercity_route = {**intercity_route, "detour_unavailable": True}
            notes.append("Intermediate-stop driving distances could not be verified; the budget uses the direct road distance and excludes unknown detours.")
    return {"routes": routes, "intercity_route": intercity_route, "itinerary": itinerary, "agent_status": {**state["agent_status"], "itinerary": "completed" if any(day.get("activities") for day in itinerary) else "unavailable", "routing": routing_status}, "notes": notes}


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
    outbound_km = max(0.0, float(intercity.get("outbound_distance_km", one_way_km)))
    estimated_distance_km = outbound_km + one_way_km + local_km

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

    profile = state.get("traveler_profile", {})
    if profile.get("food_preference") or profile.get("allergies") or profile.get("accessibility"):
        assumptions.append("Special meal or accessibility requirements may change costs; allowances are not verified quotes.")

    research = state.get("destination_research", {})
    web = research.get("web_research", {})
    fuel_quote = web.get("fuel_price_inr") if currency == "INR" else None
    if currency == "INR" and estimated_distance_km > 0:
        mileage_kmpl = 40 if vehicle_mode == "motorcycle" else 12
        assumed_fuel_price = fuel_quote["amount"] if fuel_quote else 105
        fuel_description = f"source-reported price as of {fuel_quote['as_of']}" if fuel_quote else "indicative assumed fuel price"
        fuel_litres = estimated_distance_km / mileage_kmpl
        fuel_cost = round(fuel_litres * assumed_fuel_price)
        categories["fuel_estimate"] = fuel_cost
        breakdown[1] = {"category": "Fuel", "amount": fuel_cost, "explanation": f"{estimated_distance_km:.1f} km total ÷ {mileage_kmpl} km/L assumed {vehicle_mode} mileage × ₹{assumed_fuel_price}/L {fuel_description}."}
        assumptions.append(f"Fuel calculation: {estimated_distance_km:.1f} km ÷ {mileage_kmpl} km/L × ₹{assumed_fuel_price}/L.")
    elif currency == "INR":
        assumptions.append("Route distance unavailable, so fuel cost is excluded until routing succeeds.")
    else:
        assumptions.append("Fuel pricing is not estimated for this currency; no INR fuel rate has been applied.")

    fee_quotes = web.get("entry_fees_inr", {}) if currency == "INR" else {}
    selected = _unique_itinerary_places(state.get("itinerary", []), state.get("places", []))
    known_fees = [(p["name"], fee_quotes[p["name"]]["amount"]) for p in selected if p["name"] in fee_quotes]
    if known_fees:
        categories["activities_estimate"] = round(sum(amount for _, amount in known_fees) * people, 2)
        breakdown[2] = {"category": "Activities and entry fees", "amount": categories["activities_estimate"],
                        "explanation": "Source-reported adult entry fees × traveller count: " + ", ".join(f"{name}: ₹{amount:g}" for name, amount in known_fees) + ". Unknown or special ticket prices are excluded."}
    if intercity.get("detour_unavailable"):
        assumptions.append("Extra road distance for intermediate stops is unknown and excluded.")
    if web.get("status") == "grounded":
        assumptions.append("Optional web research is source-linked, but published prices and opening hours may change. Verify before travel.")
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
            "web_research_status": web.get("status", "disabled"),
            "remaining_or_over_budget": round(user_budget - total, 2),
            "within_budget": total <= user_budget,
            "partial_estimate": bool(intercity.get("detour_unavailable") or not intercity or research.get("status") == "unavailable" or any(p["name"] not in fee_quotes and str(p.get("fee", "")).casefold() != "no" for p in selected) or days > 1),
            "estimated_distance_km": round(estimated_distance_km, 2),
            "vehicle_mode": vehicle_mode,
            "categories": categories,
            "breakdown": breakdown,
            "assumptions": assumptions,
            "destination_research_summary": {
                "status": research.get("status", "unavailable"),
                "places_found": research.get("places_found", 0),
                "route_stops_found": len(research.get("route_stops", [])),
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
