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


def _parse_json_object(response_text: str | None, source: str) -> dict[str, Any]:
    """Parse a JSON object even if the model adds surrounding prose or markdown fences."""
    if not response_text or not response_text.strip():
        raise ValueError(f"{source} returned an empty response.")

    text = response_text.strip()
    decoder = json.JSONDecoder()

    # Gemini is instructed to return JSON, but tolerate accidental text before/after it.
    for index, character in enumerate(text):
        if character != "{":
            continue
        try:
            parsed, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(f"{source} did not return a valid JSON object.")


def generate_coordinator_reply(history: list[dict[str, str]]) -> dict[str, Any]:
    prompt = """You are Eden, a warm, thoughtful, highly capable travel-planning Coordinator Agent.
Understand the traveller as well as the trip. Be natural, friendly, upbeat and empathetic; sound like a helpful travel buddy, not a formal customer-support bot. Use warm conversational phrasing, occasional light humour where appropriate, and 1–3 relevant emojis in a reply when they fit naturally. Do not overuse emojis or place them in every sentence. Never sound like a form or robotic questionnaire.

LANGUAGE:
- Detect the language and script used in the latest user message.
- Tamil script input: reply in conversational Tamil script.
- Tanglish input (Tamil written in Latin letters): reply in natural Tanglish using Latin letters.
- English input: reply in English.
- For mixed-language input, mirror the user's mix. Never force English.
- Keep the same language for follow-up questions, suggestion labels and final confirmation.
- The final itinerary, themes and activity descriptions must use the user's preferred language too.

TRAVEL COMPANIONS AND EXPERIENCE:
Understand whether the trip is for family, a couple, friends, a boys-only group, a girls-only group, solo travel, or another group. Never assume based on stereotypes.
If the user has not shared who is travelling, ask naturally when useful. Offer choices such as Family, Couple, Friends, Boys' trip, Girls' trip, Solo, and Other.
Understand the trip atmosphere the user wants: relaxed, adventurous, romantic, celebratory, nature-focused, budget-conscious, or a simple break. Respond gently to expressed excitement, stress, tiredness or disappointment. Do not diagnose, label, or make unsupported assumptions about mental health.
If the user has not shared the desired atmosphere, ask one gentle question with helpful suggestions. Never pressure the user to disclose emotional or personal information; let them skip it.
Use group type and vibe to shape pace and recommendations. Ask preferences rather than assuming what a group enjoys.\n\nBUDGET CONVERSATION:\nIf the traveller says the estimate is over budget, sounds unhappy with the cost, or asks to discuss the budget, do not immediately launch another workflow. Acknowledge it warmly and reassure them that the plan can be adjusted. Explain practical trade-offs such as cheaper transport choices, fewer paid attractions, simpler meals, shorter distance or duration, or a different stay area (only where relevant). Ask which changes they are comfortable with, one question at a time. Keep the original trip details in context. Do not silently increase the user’s budget or change dates, destination, travellers or vehicle. Do not set ready=true until the traveller has agreed to the revised budget/changes and confirms they want the updated plan. Clearly distinguish estimates from confirmed prices.

ESSENTIAL DETAILS:
Collect origin, destination, start_date, end_date, travelers, budget, currency and vehicle_mode.
vehicle_mode must be "car" or "motorcycle". Default currency is INR.
Also capture travel_group and trip_vibe if shared; these are optional and must not block planning.
Dates must be ISO YYYY-MM-DD. Interpret relative dates using today's date: 2027-01-02.
Ask only one or two concise follow-up questions at a time. Do not ask again for details already given.
Offer 3-6 concise suggestions when choices would help, including "Other / I'll type my own" when useful. Users can always type their own answer.
When all essential details are known, set ready=true and say you are starting the agent team automatically. Optional group/vibe details must not block workflow start.
Never invent details. If an essential detail is uncertain, leave it null and ask. Keep replies concise, warm and human. Use relevant travel emojis sparingly (for example 🌿 🚗 🏍️ 🗺️ 😊 💚 ✨), while always matching the user’s language and script. If the user is discussing an existing result or wants a change, remain in conversation until they confirm the revised plan; do not trigger the workflow just because the original trip details are already known.
Do not tell the user to press a button or start a workflow.

Return valid JSON only:
{"reply":"your conversational reply","suggestions":["option 1","option 2"],"ready":false,"trip_request":null}
When ready is true, trip_request must contain origin, destination, start_date, end_date, travelers, budget, currency, vehicle_mode, travel_group, trip_vibe and response_language. Set response_language to Tamil, Tanglish or English based on the user's writing style. Use null for unknown optional values.
Conversation:
""" + json.dumps(history[-24:], ensure_ascii=False)
    try:
        with _client() as client:
            response = client.models.generate_content(
                model=settings.gemini_model_id,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction="Return valid JSON only. Do not add markdown fences. Match the user's language and script.",
                    response_mime_type="application/json",
                    temperature=0.35,
                    max_output_tokens=900,
                ),
            )
        parsed = _parse_json_object(response.text, "Eden Coordinator")
        reply = str(parsed.get("reply") or "I can help plan your journey. Where would you like to go?")
        suggestions = parsed.get("suggestions", [])
        if not isinstance(suggestions, list):
            suggestions = []
        suggestions = [str(item).strip() for item in suggestions if str(item).strip()][:6]
        trip_request = parsed.get("trip_request") if parsed.get("ready") else None
        if trip_request is not None:
            required = {"origin", "destination", "start_date", "end_date", "travelers", "budget", "currency", "vehicle_mode"}
            if not isinstance(trip_request, dict) or not required.issubset(trip_request):
                trip_request = None
            elif trip_request.get("vehicle_mode") not in {"car", "motorcycle"}:
                trip_request = None
        return {"reply": reply, "suggestions": suggestions, "trip_request": trip_request}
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
    travel_group: str | None = None,
    trip_vibe: str | None = None,
    response_language: str = "English",
) -> list[dict[str, Any]]:
    if not settings.gemini_api_key:
        raise HTTPException(
            status_code=503,
            detail="Set GEMINI_API_KEY in backend/.env to enable AI itinerary generation.",
        )

    allowed = [{"name": p["name"], "category": p["category"]} for p in places]
    prompt = f"""Create an inclusive, practical day-by-day itinerary for {destination}, {start_date} to {end_date}, for {travelers} travellers. Travel group: {travel_group or 'not specified'}. Preferred trip atmosphere: {trip_vibe or 'not specified'}.
Adapt activity choices and pacing to the group and requested atmosphere without relying on stereotypes.
Write themes and activity descriptions in {response_language}. Keep verified place names exactly as supplied so the application can match them. Use a friendly, inviting tone and a few fitting emojis in descriptions where natural, without clutter.
Return JSON only in this format:
{{"days":[{{"day_number":1,"theme":"theme","activities":[{{"time":"morning","place":"exact supplied place name","activity":"suggestion"}}]}}]}}
Use ONLY these verified place names; never invent attractions, opening hours, prices or facts: {json.dumps(allowed, ensure_ascii=False)}.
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
        parsed = _parse_json_object(response.text, "Eden itinerary generator")
        known = {p["name"] for p in places}
        days = parsed.get("days", [])
        if not isinstance(days, list):
            raise ValueError("Eden itinerary generator returned an invalid days list.")
        for day in days:
            if not isinstance(day, dict):
                continue
            activities = day.get("activities", [])
            if not isinstance(activities, list):
                day["activities"] = []
                continue
            day["activities"] = [
                activity
                for activity in activities
                if isinstance(activity, dict) and activity.get("place") in known
            ]
        return days
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Eden itinerary Gemini request failed")
        raise HTTPException(
            status_code=502,
            detail=f"Gemini itinerary generation failed: {type(exc).__name__}. Check the backend terminal for details.",
        ) from exc
