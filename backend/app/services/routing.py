import httpx
from fastapi import HTTPException

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"


async def get_route(origin: tuple[float, float], destination: tuple[float, float], vehicle_mode: str = "car") -> dict:
    if vehicle_mode not in {"car", "motorcycle"}:
        raise HTTPException(status_code=422, detail="vehicle_mode must be 'car' or 'motorcycle'.")
    if vehicle_mode == "car":
        coordinates = f"{origin[1]},{origin[0]};{destination[1]},{destination[0]}"
        async with httpx.AsyncClient(timeout=25) as client:
            try:
                response = await client.get(f"{OSRM_URL}/{coordinates}", params={"overview": "false", "steps": "false"})
                response.raise_for_status()
                data = response.json()
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=502, detail="OSRM car routing service is unavailable.") from exc
        if data.get("code") != "Ok" or not data.get("routes"):
            raise HTTPException(status_code=404, detail="No car route was found.")
        summary = data["routes"][0]
        return {"distance_km": round(summary["distance"] / 1000, 2), "duration_minutes": round(summary["duration"] / 60), "mode": "car", "source": "OSRM"}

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
    return {"distance_km": round(float(summary["length"]), 2), "duration_minutes": round(float(summary["time"]) / 60), "mode": "motorcycle", "source": "Valhalla"}
