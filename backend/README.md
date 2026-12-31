# Backend

Python backend for the Travel Planning Multi-Agent AI application.

## Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)

PostgreSQL will be required when database persistence is introduced. The current health-check API does not require a database connection.

## Setup

From the `backend/` directory:

```bash
uv sync
```

Create a local `.env` file from the example:

```bash
copy .env.example .env
```

Update the values in `.env` when configuring PostgreSQL and Hugging Face. Do not commit the real `.env` file or credentials.

## Run the API

```bash
uv run fastapi dev app/main.py
```

Open the interactive API documentation at:

- http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/api/health

A successful health check returns:

```json
{"status": "healthy"}
```

## Current scope

- FastAPI application and CORS configuration
- Environment-based settings
- Health-check endpoint
- Initial validated trip-planning request schema

LangGraph agents, PostgreSQL persistence, external travel-data integrations and the trip-planning endpoint will be added in later milestones.
