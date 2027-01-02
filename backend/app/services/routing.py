import httpx
from fastapi import HTTPException

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"


def _decode_polyline6(encoded: str) -> list[list[float]]:
    """Valhalla encodes latitude/longitude at six decimal places."""
    points = []
    index = latitude = longitude = 0
    try:
        while index < len(encoded):
            values = []
            for _ in range(2):
                result = shift = 0
                while True:
                    value = ord(encoded[index]) - 63
                    index += 1
                    if value < 0 or value > 63 or shift > 30:
                        return []
                    result |= (value & 31) << shift
                    shift += 5
                    if value < 32:
                        break
                values.append(~(result >> 1) if result & 1 else result >> 1)
            latitude += values[0]
            longitude += values[1]
            points.append([latitude / 1_000_000, longitude / 1_000_000])
    except (IndexError, TypeError):
        return []
    return points


async def get_route(origin: tuple[float, float], destination: tuple[float, float], vehicle_mode: str = "car", *, include_geometry: bool = False) -> dict:
    if vehicle_mode not in {"car", "motorcycle"}:
        raise HTTPException(status_code=422, detail="vehicle_mode must be 'car' or 'motorcycle'.")
    if vehicle_mode == "car":
        coordinates = f"{origin[1]},{origin[0]};{destination[1]},{destination[0]}"
        async with httpx.AsyncClient(timeout=25) as client:
            try:
                response = await client.get(f"{OSRM_URL}/{coordinates}", params={"overview": "full" if include_geometry else "false", "geometries": "geojson", "steps": "false"})
                response.raise_for_status()
                data = response.json()
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=502, detail="OSRM car routing service is unavailable.") from exc
        if data.get("code") != "Ok" or not data.get("routes"):
            raise HTTPException(status_code=404, detail="No car route was found.")
        summary = data["routes"][0]
        result = {"distance_km": round(summary["distance"] / 1000, 2), "duration_minutes": round(summary["duration"] / 60), "mode": "car", "source": "OSRM"}
        if include_geometry:
            geometry = summary.get("geometry", {}).get("coordinates", [])
            result["geometry"] = [[point[1], point[0]] for point in geometry if isinstance(point, list) and len(point) >= 2]
        return result

    payload = {"locations": [{"lat": origin[0], "lon": origin[1]}, {"lat": destination[0], "lon": destination[1]}], "costing": "motorcycle", "units": "kilometers"}
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            response = await client.post(VALHALLA_URL, json=payload)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="Motorcycle routing service is unavailable.") from exc
    summary = data.get("trip", {}).get("summary", {})
    if data.get("trip", {}).get("status") != 0 or not summary:
        raise HTTPException(status_code=404, detail="No motorcycle route was found.")
    result = {"distance_km": round(float(summary["length"]), 2), "duration_minutes": round(float(summary["time"]) / 60), "mode": "motorcycle", "source": "Valhalla"}
    if include_geometry:
        points = []
        for leg in data.get("trip", {}).get("legs", []):
            points.extend(_decode_polyline6(leg.get("shape") or ""))
        result["geometry"] = points
    return result
