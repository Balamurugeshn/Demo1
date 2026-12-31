from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column
from sqlalchemy.types import JSON
from sqlmodel import Field, SQLModel


class TripResult(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    trip_id: UUID = Field(foreign_key="trip.id", index=True)
    weather_data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    budget_data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    final_plan: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), nullable=False)
