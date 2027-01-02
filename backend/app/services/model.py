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


def generate_coordinator_reply(history: list[dict[str, str]]) -> str:
    prompt = """You are Eden, a friendly travel-planning Coordinator Agent. Speak directly to the traveler.
Help clarify origin, destination, dates, number of travelers, budget in INR, and transport (car or motorcycle).
Ask only for missing essential details. Do not claim that other agents have run or that live data has been checked.
When the traveler is ready, explain that they can start the agent workflow from the trip details panel.
Keep replies concise and conversational. Conversation:
""" + json.dumps(history[-16:], ensure_ascii=False)
    try:
        with _client() as client:
            response = client.models.generate_content(
                model=settings.gemini_model_id,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.4, max_output_tokens=500),
            )
        return (response.text or "I can help plan your journey. Where would you like to go?").strip()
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
