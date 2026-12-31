# Backend

FastAPI backend for the Travel Planning Multi-Agent AI application.

## Requirements

- Python 3.12+
- uv
- PostgreSQL 15+
- A Hugging Face token for LLM itinerary generation

## Local setup

Run in PowerShell from `backend/`:

```powershell
uv sync
Copy-Item .env.example .env
```

Set `DATABASE_URL` in `.env` to your local PostgreSQL database. URL-encode special characters in the password (for example, `@` becomes `%40`). Set `HUGGINGFACE_API_TOKEN` to a token created in your Hugging Face account. Keep `.env` private and never commit it.

```powershell
uv run alembic upgrade head
uv run fastapi dev app/main.py
```

Swagger: http://127.0.0.1:8000/docs

## Phase 3 integrations

- Weather: Open-Meteo geocoding and forecast APIs; no API key. Forecast is limited to the available forecast window.
- Places: OpenStreetMap Nominatim and Overpass APIs. Respect their usage policies and rate limits.
- Routing: public OSRM demo server, driving routes only. It is a shared demo service and not intended for production traffic.
- LLM: Hugging Face InferenceClient chat completion. Configure a model that currently supports the chat-completion task with an available provider. Model access, provider availability, quotas and pricing can change; the token does not guarantee free inference.
- Orchestration: LangGraph with Coordinator, Weather, Itinerary and Budget nodes.

## API

- `GET /api/health`
- `GET /api/health/database`
- `GET /api/weather?city=Chennai&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
- `GET /api/places?city=Chennai&limit=12`
- `GET /api/routes?origin_lat=...&origin_lon=...&destination_lat=...&destination_lon=...`
- `POST /api/trips/plan`
- `GET /api/trips`
- `GET /api/trips/{trip_id}`
- `DELETE /api/trips/{trip_id}`

## Planning limitations

The budget agent currently returns transparent illustrative estimates, not live hotel, ticket or fare quotes. Accommodation and intercity fares are excluded. Routing uses driving routes. Weather may be unavailable for dates outside Open-Meteo's forecast window. AI-generated itinerary activities are filtered to names returned by OpenStreetMap; the model is not a source of place facts.

## Database

The initial migration creates `trip` and `itinerary`. The next migration adds `tripresult` for weather, budget and final plan JSON.

## Tests

```powershell
uv run pytest
uv run ruff check app tests
```
