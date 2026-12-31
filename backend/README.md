# Backend

Python backend for the Travel Planning Multi-Agent AI application.

## Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL 15 or newer for database-backed features

## Setup

Run these commands from the `backend/` directory:

```powershell
uv sync
Copy-Item .env.example .env
```

Edit `.env` and set `DATABASE_URL` to your local PostgreSQL database. Example:

```env
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/travel_planner
```

URL-encode special characters in the password (for example, `@` becomes `%40`). Never commit your real `.env` file or credentials.

Create a PostgreSQL database named `travel_planner` before running migrations.

## Database migrations

Apply the schema:

```powershell
uv run alembic upgrade head
```

To create a migration after changing SQLModel models:

```powershell
uv run alembic revision --autogenerate -m "describe the change"
```

To roll back one migration:

```powershell
uv run alembic downgrade -1
```

## Run the API

```powershell
uv run fastapi dev app/main.py
```

Open:

- API documentation: http://127.0.0.1:8000/docs
- API health: http://127.0.0.1:8000/api/health
- Database health: http://127.0.0.1:8000/api/health/database

## Weather integration (Phase 3A)

The `GET /api/weather` endpoint uses the free Open-Meteo Geocoding and Forecast APIs. No API key is required.

Example:

```text
GET /api/weather?city=Chennai&start_date=2026-12-31&end_date=2027-01-03
```

Open-Meteo's forecast endpoint provides up to 16 days of forecast data. This endpoint rejects dates outside its supported forecast window rather than inventing weather. Weather values are returned with the source and location metadata.

## Current database tables

- `trip`: origin, destination, travel dates, traveller count, budget and currency.
- `itinerary`: trip reference, day number and activities stored as JSON.

## Current scope

- FastAPI application and CORS
- Environment-based settings
- SQLModel engine and session dependency
- Trip and itinerary models with Alembic migrations
- API and database health endpoints
- Open-Meteo geocoding and daily weather forecast endpoint

Next milestones add place discovery, routing, model integration and LangGraph agents.
