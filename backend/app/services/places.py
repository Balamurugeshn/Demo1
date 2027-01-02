from typing import Any

import httpx
from fastapi import HTTPException

from app.config import settings

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
TOURISM_CATEGORIES = {"attraction", "museum", "gallery", "viewpoint", "zoo", "theme_park"}


async def search_city(city: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=25, headers={"User-Agent": settings.user_agent}) as client:
        try:
            response = await client.get(
                NOMINATIM_URL,
                params={"q": city, "format": "jsonv2", "limit": 1},
            )
            response.raise_for_status()
            results = response.json()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="OpenStreetMap geocoding is unavailable.") from exc
    if not results:
        raise HTTPException(status_code=404, detail=f"Location '{city}' was not found.")
    item = results[0]
    return {
        "name": item.get("name") or city,
        "display_name": item.get("display_name"),
        "latitude": float(item["lat"]),
        "longitude": float(item["lon"]),
    }


async def search_attractions(city: str, limit: int = 12) -> list[dict[str, Any]]:
    location = await search_city(city)
    lat, lon = location["latitude"], location["longitude"]
    south, north, west, east = lat - 0.12, lat + 0.12, lon - 0.12, lon + 0.12
    query = f"""[out:json][timeout:20];(
      node["tourism"~"attraction|museum|gallery|viewpoint|zoo|theme_park"]({south},{west},{north},{east});
      way["tourism"~"attraction|museum|gallery|viewpoint|zoo|theme_park"]({south},{west},{north},{east});
      relation["tourism"~"attraction|museum|gallery|viewpoint|zoo|theme_park"]({south},{west},{north},{east});
    );out center tags;"""
    async with httpx.AsyncClient(timeout=35, headers={"User-Agent": settings.user_agent}) as client:
        try:
            response = await client.post(OVERPASS_URL, data={"data": query})
            response.raise_for_status()
            elements = response.json().get("elements", [])
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="OpenStreetMap attraction search is unavailable.") from exc
    places: list[dict[str, Any]] = []
    seen: set[str] = set()
    for element in elements:
        tags = element.get("tags", {})
        name = tags.get("name")
        category = tags.get("tourism")
        center = element.get("center", element)
        if (
            not name or category not in TOURISM_CATEGORIES
            or name.casefold() in seen or "lat" not in center or "lon" not in center
        ):
            continue
        seen.add(name.casefold())
        places.append({
            "name": name,
            "category": category,
            "description": tags.get("description"),
            "latitude": float(center["lat"]),
            "longitude": float(center["lon"]),
            "fee": tags.get("fee"),
            "charge": tags.get("charge"),
            "opening_hours": tags.get("opening_hours"),
            "website": tags.get("website") or tags.get("contact:website"),
            "address": ", ".join(part for part in [tags.get("addr:street"), tags.get("addr:city")] if part) or None,
            "source": "OpenStreetMap",
        })
        if len(places) >= limit:
            break
    return places
