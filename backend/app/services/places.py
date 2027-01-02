import asyncio
import logging
from collections import OrderedDict
from time import monotonic
from typing import Any

import httpx
from fastapi import HTTPException

from app.config import settings

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_FALLBACK_URL = "https://overpass.private.coffee/api/interpreter"
logger = logging.getLogger(__name__)
# Small, per-worker caches reduce duplicate calls to community services.
_CACHE_TTL_SECONDS = 900
_CACHE_LIMIT = 128
_city_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
_attraction_cache: OrderedDict[tuple[str, int], tuple[float, list[dict[str, Any]]]] = OrderedDict()
_geocode_lock = asyncio.Lock()
_last_geocode_request = 0.0


def _cached(cache, key):
    entry = cache.get(key)
    if entry is None:
        return None
    expires, value = entry
    if expires <= monotonic():
        cache.pop(key, None)
        return None
    cache.move_to_end(key)
    return value


def _remember(cache, key, value):
    cache[key] = (monotonic() + _CACHE_TTL_SECONDS, value)
    cache.move_to_end(key)
    while len(cache) > _CACHE_LIMIT:
        cache.popitem(last=False)


TOURISM_CATEGORIES = {"attraction", "museum", "gallery", "viewpoint", "zoo", "theme_park"}


def _location_attraction_category(item: dict[str, Any]) -> str | None:
    """Recognize a named destination that the geocoder identifies as a real attraction."""
    category = item.get("category") or item.get("class")
    kind = item.get("type")
    if category == "tourism" and kind in TOURISM_CATEGORIES:
        return kind
    if category == "amenity" and kind == "place_of_worship":
        return "place_of_worship"
    if category == "historic" and isinstance(kind, str):
        return "historic"
    if category == "leisure" and kind in {"park", "nature_reserve", "garden"}:
        return kind
    return None


async def search_city(city: str) -> dict[str, Any]:
    global _last_geocode_request
    key = city.strip().casefold()
    async with _geocode_lock:
        cached = _cached(_city_cache, key)
        if cached is not None:
            return cached
        # Public Nominatim requires at most one request per second.
        await asyncio.sleep(max(0.0, 1.1 - (monotonic() - _last_geocode_request)))
        _last_geocode_request = monotonic()
        async with httpx.AsyncClient(timeout=20, headers={"User-Agent": settings.user_agent}) as client:
            try:
                response = await client.get(
                    NOMINATIM_URL,
                    params={"q": city, "format": "jsonv2", "limit": 1},
                )
                response.raise_for_status()
                results = response.json()
                if not isinstance(results, list):
                    raise ValueError("Unexpected Nominatim response format")
                if not results:
                    raise HTTPException(status_code=404, detail=f"Location '{city}' was not found.")
                item = results[0]
                location = {
                    "name": item.get("name") or city,
                    "display_name": item.get("display_name"),
                    "latitude": float(item["lat"]),
                    "longitude": float(item["lon"]),
                    "attraction_category": _location_attraction_category(item),
                }
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
                logger.warning("Nominatim geocoding failed: %s", type(exc).__name__)
                if isinstance(exc, httpx.HTTPStatusError):
                    logger.warning("Nominatim returned HTTP %s", exc.response.status_code)
                raise HTTPException(status_code=502, detail="OpenStreetMap geocoding is unavailable.") from exc
        _remember(_city_cache, key, location)
        return location


async def _fetch_overpass(query: str) -> list[dict[str, Any]]:
    last_error: Exception | None = None
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(22, connect=6),
        headers={"User-Agent": settings.user_agent},
    ) as client:
        for index, endpoint in enumerate((OVERPASS_URL, OVERPASS_FALLBACK_URL)):
            if index:
                await asyncio.sleep(1)
            try:
                response = await client.post(endpoint, data={"data": query})
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                    raise ValueError("Unexpected Overpass response format")
                # Overpass sometimes returns HTTP 200 with a runtime-error remark.
                if payload.get("remark"):
                    raise ValueError("Overpass returned an incomplete result")
                return payload["elements"]
            except httpx.HTTPStatusError as exc:
                last_error = exc
                code = exc.response.status_code
                logger.warning("Overpass request failed: endpoint=%s status=%s", endpoint, code)
                # Respect rate limits and access restrictions rather than bypassing them.
                if code != 408 and not 500 <= code < 600:
                    break
            except (httpx.RequestError, ValueError) as exc:
                last_error = exc
                logger.warning("Overpass request failed: endpoint=%s error=%s", endpoint, type(exc).__name__)
    raise HTTPException(status_code=502, detail="OpenStreetMap attraction search is unavailable.") from last_error


def _parse_attractions(elements: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    places: list[dict[str, Any]] = []
    seen: set[str] = set()
    for element in elements:
        if not isinstance(element, dict):
            continue
        tags = element.get("tags", {})
        if not isinstance(tags, dict):
            continue
        name = tags.get("name")
        category = tags.get("tourism")
        if not isinstance(category, str):
            category = ""
        if category not in TOURISM_CATEGORIES and tags.get("amenity") == "place_of_worship":
            category = "place_of_worship"
        elif category not in TOURISM_CATEGORIES and tags.get("historic"):
            category = "historic"
        center = element.get("center", element)
        if (
            not isinstance(name, str) or not name or not isinstance(category, str) or category not in TOURISM_CATEGORIES | {"place_of_worship", "historic"}
            or name.casefold() in seen or not isinstance(center, dict) or "lat" not in center or "lon" not in center
        ):
            continue
        try:
            latitude, longitude = float(center["lat"]), float(center["lon"])
        except (TypeError, ValueError):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        seen.add(name.casefold())
        places.append({
            "name": name,
            "category": category,
            "description": tags.get("description"),
            "latitude": latitude,
            "longitude": longitude,
            "fee": tags.get("fee"),
            "charge": tags.get("charge"),
            "opening_hours": tags.get("opening_hours"),
            "website": tags.get("website") or tags.get("contact:website"),
            "address": ", ".join(part for part in [tags.get("addr:street"), tags.get("addr:city")] if part) or None,
            "source": "OpenStreetMap",
            "has_wikidata": bool(tags.get("wikidata")),
        })
        if len(places) >= limit:
            break
    return places


async def search_attractions(city: str, limit: int = 12) -> list[dict[str, Any]]:
    key = (city.strip().casefold(), limit)
    cached = _cached(_attraction_cache, key)
    if cached is not None:
        return cached
    location = await search_city(city)
    lat, lon = location["latitude"], location["longitude"]
    # Search named attractions in a bounded area, with limited server runtime/output.
    max_results = min(max(limit * 4, 12), 120)
    query = f"""[out:json][timeout:12];
      (nwr["tourism"~"^(attraction|museum|gallery|viewpoint|zoo|theme_park)$"]["name"](around:10000,{lat},{lon});
      nwr["amenity"="place_of_worship"]["name"]["wikidata"](around:10000,{lat},{lon});
      nwr["historic"]["name"]["wikidata"](around:10000,{lat},{lon}););
      out center tags {max_results};"""
    elements = await _fetch_overpass(query)
    places = _parse_attractions(elements, limit)
    _remember(_attraction_cache, key, places)
    return places
