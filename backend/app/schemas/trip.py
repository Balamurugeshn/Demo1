from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class BudgetPreferences(BaseModel):
    """Explicit allowances for the entire trip, in the trip's currency."""
    food_total: float | None = Field(default=None, ge=0, le=1_000_000_000, allow_inf_nan=False)
    miscellaneous_total: float | None = Field(default=None, ge=0, le=1_000_000_000, allow_inf_nan=False)


class TripPlanRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=120)
    destination: str = Field(min_length=2, max_length=120)
    start_date: date
    end_date: date
    travelers: int = Field(default=1, ge=1, le=20)
    budget: float = Field(gt=0, allow_inf_nan=False)
    budget_preferences: BudgetPreferences = Field(default_factory=BudgetPreferences)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    vehicle_mode: Literal["car", "motorcycle"] = "car"
    estimated_one_way_km: float | None = Field(default=None, gt=0, le=20000, allow_inf_nan=False)
    mileage_kmpl: float | None = Field(default=None, gt=0, le=200, allow_inf_nan=False)
    fuel_price_per_litre: float | None = Field(default=None, gt=0, le=100000, allow_inf_nan=False)
    travel_group: str | None = Field(default=None, max_length=40)
    trip_vibe: str | None = Field(default=None, max_length=120)
    response_language: Literal["Tamil", "Tanglish", "English"] = "English"

    @model_validator(mode="after")
    def validate_dates(self) -> "TripPlanRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        if self.currency != self.currency.upper():
            raise ValueError("currency must be uppercase.")
        return self


class BudgetReviewContext(BaseModel):
    """Previously displayed estimate, used as conversational context only."""
    estimated_total: float = Field(ge=0, allow_inf_nan=False)
    categories: dict[str, float] = Field(default_factory=dict, max_length=10)
    fuel_estimate_status: Literal["estimated", "unavailable"] | None = None
    estimated_distance_km: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    trip_request: TripPlanRequest | None = None


class TripPlanResponse(BaseModel):
    trip_id: str
    origin: str
    destination: str
    start_date: date
    end_date: date
    travelers: int
    currency: str
    vehicle_mode: str = "car"
    weather: dict
    places: list[dict]
    routes: list[dict]
    intercity_route: dict | None = None
    destination_research: dict = Field(default_factory=dict)
    itinerary: list[dict]
    budget: dict
    agent_status: dict[str, str]
    notes: list[str] = Field(default_factory=list)
