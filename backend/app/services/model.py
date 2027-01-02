import json
import logging
from typing import Any

from fastapi import HTTPException
from google import genai
from google.genai import types

from app.config import settings

logger = logging.getLogger(__name__)


def _client() -> genai.Client:
    if not settings.gemini_api_key:
        raise HTTPException(status_code=503, detail="Set GEMINI_API_KEY in backend/.env to enable Eden.")
    return genai.Client(api_key=settings.gemini_api_key)


def generate_coordinator_reply(history: list[dict[str, str]]) -> dict[str, Any]:
    prompt = """You are Eden, a friendly and capable travel-planning Coordinator Agent.
Have a natural conversation and collect these trip details:
origin, destination, start_date, end_date, travelers, budget, currency, vehicle_mode.
vehicle_mode must be either "car" or "motorcycle". Default currency is INR.
Dates must be ISO format YYYY-MM-DD. Interpret relative dates using today's date: 2027-01-02.
Ask concise follow-up questions only for essential details that are missing or ambiguous.
Do not say that the user must press a button or start a workflow.
When all required details are clearly known, set ready=true and provide a short confirmation that you are starting the agent team automatically.
Never invent a detail. If a detail is uncertain, leave it null and ask.
Return valid JSON only, with exactly this shape:
{"reply":"your conversational reply","ready":false,"trip_request":null}
When ready is true, trip_request must contain origin, destination, start_date, end_date, travelers, budget, currency, vehicle_mode.
Conversation:
""" + json.dumps(history[-20:], ensure_ascii=False)
    try:
        with _client() as client:
            response = client.models.generate_content(
                model=settings.gemini_model_id,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction="Return valid JSON only. Do not add markdown fences.",
                    response_mime_type="application/json",
                    temperature=0.3,
                    max_output_tokens=700,
                ),
            )
        parsed = json.loads(response.text or "{}")
        reply = str(parsed.get("reply") or "I can help plan your journey. Where would you like to go?")
        trip_request = parsed.get("trip_request") if parsed.get("ready") else None
        if trip_request is not None:
            required = {"origin", "destination", "start_date", "end_date", "travelers", "budget", "currency", "vehicle_mode"}
            if not isinstance(trip_request, dict) or not required.issubset(trip_request):
                trip_request = None
            elif trip_request.get("vehicle_mode") not in {"car", "motorcycle"}:
                trip_request = None
        return {"reply": reply, "trip_request": trip_request}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Eden Coordinator Gemini request failed")
        raise HTTPException(status_code=502, detail=f"Eden could not generate a reply: {type(exc).__name__}. Check the backend terminal for the full error.") from exc

def generate_itinerary(
    destination: str,
    start_date: str,
    end_date: str,
    travelers: int,
    places: list[dict[str, Any]],
    weather: dict[str, Any],
) -> list[dict[str, Any]]:
    if not settings.gemini_api_key:
        raise HTTPException(
            status_code=503,
            detail="Set GEMINI_API_KEY in backend/.env to enable AI itinerary generation.",
        )

    allowed = [{"name": p["name"], "category": p["category"]} for p in places]
    prompt = f"""Create an inclusive day-by-day itinerary for {destination}, {start_date} to {end_date}, for {travelers} travelers.
Return JSON only in this format:
{{"days":[{{"day_number":1,"theme":"theme","activities":[{{"time":"morning","place":"exact supplied place name","activity":"suggestion"}}]}}]}}
Use ONLY these verified place names; never invent attractions, hours, prices or facts: {json.dumps(allowed)}.
Consider this weather data: {json.dumps(weather)}. If no places are supplied, return empty activities.
The number of days should match the inclusive date range."""

    try:
        with _client() as client:
            response = client.models.generate_content(
                model=settings.gemini_model_id,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction="Return valid JSON only. Never invent place names.",
                    response_mime_type="application/json",
                    temperature=0.2,
                    max_output_tokens=1800,
                ),
            )
        parsed = json.loads(response.text or "")
        known = {p["name"] for p in places}
        days = parsed.get("days", [])
        for day in days:
            day["activities"] = [
                activity
                for activity in day.get("activities", [])
                if activity.get("place") in known
            ]
        return days
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Gemini itinerary generation failed; check model access, API key and quota.",
        ) from exc
