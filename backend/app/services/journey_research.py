"""Find real mapped landmarks near the actual road route, not a straight-line guess."""
from math import cos, hypot, radians
from typing import Any

from app.services.places import _fetch_overpass, _parse_attractions


def route_proximity(point: list[float], path: list[list[float]]) -> tuple[float, float]:
    """Approximate perpendicular distance in km and fractional progress on a road polyline."""
    lat, lon = point
    scale = 111.32 * cos(radians(lat))
    closest = float("inf")
    traveled = best_progress = 0.0
    for first, second in zip(path, path[1:]):
        ax, ay = (first[1] - lon) * scale, (first[0] - lat) * 111.32
        bx, by = (second[1] - lon) * scale, (second[0] - lat) * 111.32
        dx, dy = bx - ax, by - ay
        length = hypot(dx, dy)
        fraction = max(0.0, min(1.0, -(ax * dx + ay * dy) / (length * length))) if length else 0.0
        distance = hypot(ax + fraction * dx, ay + fraction * dy)
        if distance < closest:
            closest = distance
            best_progress = traveled + fraction * length
        traveled += length
    return closest, best_progress / traveled if traveled else 0.0


def route_sample(path: list[list[float]], maximum: int = 40) -> list[list[float]]:
    if len(path) <= maximum:
        return path
    return [path[round(i * (len(path) - 1) / (maximum - 1))] for i in range(maximum)]


async def search_route_attractions(path: list[list[float]], distance_km: float,
                                   limit: int = 8) -> list[dict[str, Any]]:
    if len(path) < 2 or distance_km < 40:
        return []
    coordinates = ",".join(f"{lat:.5f},{lon:.5f}" for lat, lon in route_sample(path))
    around = f"(around:3500,{coordinates})"
    query = f"""[out:json][timeout:15];(
      nwr["tourism"~"^(attraction|museum|gallery|viewpoint|zoo|theme_park)$"]["name"]["wikidata"]{around};
      nwr["amenity"="place_of_worship"]["name"]["wikidata"]{around};
      nwr["historic"]["name"]["wikidata"]{around};
    );out center tags 160;"""
    elements = await _fetch_overpass(query)
    candidates = []
    for place in _parse_attractions(elements, 160):
        distance, progress = route_proximity([place["latitude"], place["longitude"]], path)
        # Separate intermediate stops from origin and destination area attractions.
        if distance <= 3.5 and 5 <= progress * distance_km <= distance_km - 5:
            candidates.append({**place, "stop_type": "en_route",
                               "distance_from_route_km": round(distance, 2),
                               "route_progress": round(progress, 5)})
    # Keep candidates across the journey, not just a dense city near the start.
    sections: dict[int, list[dict[str, Any]]] = {}
    for candidate in candidates:
        bucket = min(3, int(candidate["route_progress"] * 4))
        sections.setdefault(bucket, []).append(candidate)
    for section in sections.values():
        section.sort(key=lambda place: place["distance_from_route_km"])
    chosen = []
    while len(chosen) < limit and any(sections.values()):
        for section in sections.values():
            if section and len(chosen) < limit:
                chosen.append(section.pop(0))
    return sorted(chosen, key=lambda place: place["route_progress"])
