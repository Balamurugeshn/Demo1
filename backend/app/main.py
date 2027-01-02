from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.config import settings
from app.api.auth import router as auth_router

app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    description="Backend API for the Travel Planning Multi-Agent AI application.",
)

# Keep the configured origins, and explicitly allow both common local Vite
# hostnames. Browsers treat localhost and 127.0.0.1 as different origins.
allowed_origins = list(dict.fromkeys([
    *settings.cors_origins,
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")
app.include_router(auth_router, prefix="/api")


@app.get("/", tags=["Root"])
async def root() -> dict[str, str]:
    return {"message": "Eden Travel Assistant API is running."}
