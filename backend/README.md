# Eden API

Start with the [full setup guide](../README.md#1-get-the-code-and-tools) for Python 3.12+, uv, PostgreSQL, Gemini, JWT, optional Google Sign-In, search and Render. Copy [.env.example](.env.example) to `.env` once and fill it in using [step 4](../README.md#4-configure-the-backend-and-create-a-jwt-secret).

From `backend/` with the correct database selected, run the following.

```sh
uv sync
uv run --env-file .env alembic upgrade head
uv run --env-file .env alembic current
uv run --env-file .env uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

[Swagger](http://127.0.0.1:8000/docs) · [Database health](http://127.0.0.1:8000/api/health/database) · [API reference](../README.md#api-reference) · [Troubleshooting](../README.md#troubleshooting)

Run tests and lint separately from the server.

```sh
uv run pytest
uv run ruff check app tests
```
