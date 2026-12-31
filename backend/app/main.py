from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import router as api_router

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Backend API for the Travel Planning Multi-Agent AI application.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")


@app.get("/", tags=["Root"])
async def root() -> dict[str, str]:
    return {"message": "Travel Planning Multi-Agent API is running."}
