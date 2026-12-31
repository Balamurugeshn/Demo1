# Backend

Python API built with FastAPI. The agent workflow will be implemented with LangGraph.

## Setup

From this directory:

```bash
uv sync
uv run fastapi dev app/main.py
```

The API health endpoint will be available at `http://127.0.0.1:8000/api/health`.

## Planned components

- `app/main.py` — FastAPI application entry point
- `app/agents/` — coordinator, weather, itinerary and budget agents
- `app/graph/` — LangGraph state and workflow
- `app/services/` — external API integrations
- `app/schemas/` — request and response models
- `app/database/` — SQLModel and PostgreSQL setup
