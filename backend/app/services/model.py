import json
from typing import Any

from fastapi import HTTPException
from huggingface_hub import InferenceClient

from app.config import settings


def generate_itinerary(
    destination: str,
    start_date: str,
    end_date: str,
    travelers: int,
    places: list[dict[str, Any]],
    weather: dict[str, Any],
) -> list[dict[str, Any]]:
    if not settings.huggingface_api_token:
        raise HTTPException(
            status_code=503,
            detail="Set HUGGINGFACE_API_TOKEN in backend/.env to enable AI itinerary generation.",
        )
    client = InferenceClient(model=settings.huggingface_model_id, token=settings.huggingface_api_token, timeout=60)
    allowed = [{"name": p["name"], "category": p["category"]} for p in places]
    prompt = f"""Return JSON only: {{"days":[{{"day_number":1,"theme":"theme","activities":[{{"time":"morning","place":"exact supplied place name","activity":"suggestion"}}]}}]}}.
Create an inclusive day-by-day itinerary for {destination}, {start_date} to {end_date}, {travelers} travelers.
Use ONLY these verified place names; never invent attractions, hours, prices or facts: {json.dumps(allowed)}.
Consider this weather data: {json.dumps(weather)}. If no places are supplied, return empty activities.
The number of days should match the inclusive date range."""
    try:
        response = client.chat_completion(
            messages=[
                {"role": "system", "content": "Return valid JSON only. Never invent place names."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=1800,
            temperature=0.2,
        )
        content = response.choices[0].message.content or ""
        parsed = json.loads(content)
        known = {p["name"] for p in places}
        days = parsed.get("days", [])
        for day in days:
            day["activities"] = [a for a in day.get("activities", []) if a.get("place") in known]
        return days
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Hugging Face itinerary generation failed; check model access, token and quota.",
        ) from exc
