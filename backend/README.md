# Backend

Python backend for the Travel Planning Multi-Agent AI application.

## Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL 15 or newer for database-backed features

## Setup

Run these commands from the `backend/` directory:

```bash
uv sync
copy .env.example .env
```

Edit `.env` and set `DATABASE_URL` to your local PostgreSQL database. Example:

```env
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/travel_planner
```

Create a PostgreSQL database named `travel_planner` before running migrations. Never commit your real `.env` file or credentials.

## Database migrations

Apply the initial schema:

```bash
uv run alembic upgrade head
```

To create a migration after changing SQLModel models:

```bash
uv run alembic revision --autogenerate -m "describe the change"
```

To roll back one migration:

```bash
uv run alembic downgrade -1
```

## Run the API

```bash
uv run fastapi dev app/main.py
```

Open:

- API documentation: http://127.0.0.1:8000/docs
- API health: http://127.0.0.1:8000/api/health
- Database health: http://127.0.0.1:8000/api/health/database

The database health endpoint returns HTTP 503 when the database is not configured or cannot be reached.

## Current database tables

- `trip`: origin, destination, travel dates, traveller count, budget and currency.
- `itinerary`: trip reference, day number and activities stored as JSON.

## Current scope

- FastAPI application and CORS
- Environment-based settings
- SQLModel engine and session dependency
- Trip and itinerary models
- Alembic initial migration
- API and database health endpoints

LangGraph agents, external travel-data integrations and trip planning endpoints will be added in later milestones.
