from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.database.engine import get_engine

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}


@router.get("/health/database", tags=["Health"])
def database_health_check() -> dict[str, str]:
    try:
        engine = get_engine()
        with Session(engine) as session:
            session.exec(text("SELECT 1"))
        return {"status": "connected"}
    except (RuntimeError, SQLAlchemyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured or is unavailable.",
        ) from exc
