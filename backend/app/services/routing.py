import httpx
from fastapi import HTTPException

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"


async def get_route(origin: tuple[float, float], destination: tuple[float, float]) -> dict:
    coordinates = f"{origin[1]},{origin[0]};{destination[1]},{destination[0]}"
    async with httpx.AsyncClient(timeout=20) as client:
        try:
            response = await client.get(
                f"{OSRM_URL}/{coordinates}",
                params={"overview": "false", "steps": "false"},
            )
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="OSRM routing service is unavailable.") from exc
    if data.get("code") != "Ok" or not data.get("routes"):
        raise HTTPException(status_code=404, detail="No driving route was found.")
    route = data["routes"][0]
    return {
        "distance_km": round(route["distance"] / 1000, 2),
        "duration_minutes": round(route["duration"] / 60),
        "mode": "driving",
        "source": "OSRM",
    }
