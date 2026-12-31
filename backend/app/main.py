from fastapi import FastAPI

app = FastAPI(
    title="Travel Planning Multi-Agent API",
    version="0.1.0",
    description="API for generating travel plans with a multi-agent workflow.",
)


@app.get("/api/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}
