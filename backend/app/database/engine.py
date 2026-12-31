from functools import lru_cache

from sqlalchemy.engine import Engine
from sqlmodel import create_engine

from app.config import settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured.")

    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
    )
