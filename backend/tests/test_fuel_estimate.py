"""Fuel estimates must not silently disappear when a routing provider fails."""
import asyncio
from datetime import date

from app.agents.graph import budget_agent
from app.schemas.trip import TripPlanRequest
from app.services.model import _coordinator_decision


def request(**kwargs):
    return TripPlanRequest(origin="Perungudi, Chennai", destination="Vadapalani, Chennai",
                           start_date=date(2027, 1, 3), end_date=date(2027, 1, 3),
                           budget=500, vehicle_mode="motorcycle", **kwargs)


def budget(trip, **state):
    return asyncio.run(budget_agent({"request": trip.model_dump(), **state}))


def test_verified_round_trip_and_local_fuel():
    result = budget(request(mileage_kmpl=40, fuel_price_per_litre=100),
                    intercity_route={"distance_km": 12}, routes=[{"distance_km": 4}])["budget"]
    assert result["estimated_distance_km"] == 28
    assert result["categories"]["fuel_estimate"] == 70
    assert result["estimated_total"] == 520
    assert not result["within_budget"]
    assert result["distance_source"] == "road_route"


def test_user_distance_is_used_when_router_unavailable():
    result = budget(request(estimated_one_way_km=12, mileage_kmpl=40, fuel_price_per_litre=100))["budget"]
    assert result["estimated_distance_km"] == 24
    assert result["categories"]["fuel_estimate"] == 60
    assert result["distance_source"] == "traveler_estimate"
    assert result["partial_estimate"]


def test_map_coordinates_produce_labeled_approximate_fuel():
    result = budget(request(), route_endpoints={"origin": [12.96, 80.24], "destination": [13.05, 80.21]})["budget"]
    assert result["estimated_distance_km"] > 20
    assert result["categories"]["fuel_estimate"] > 0
    assert result["distance_source"] == "coordinate_estimate"
    assert result["partial_estimate"]
    assert any("not a verified driving route" in text for text in result["assumptions"])


def test_unknown_distance_leaves_fuel_unknown_not_zero():
    result = budget(request(), route_endpoints={"origin": [13, 80], "destination": [13, 80]})
    data = result["budget"]
    assert data["estimated_total"] == 450
    assert data["estimated_distance_km"] is None
    assert "fuel_estimate" not in data["categories"]
    assert data["fuel_estimate_status"] == "unavailable"
    assert data["breakdown"][1]["amount"] is None
    assert data["partial_estimate"]
    assert result["agent_status"]["budget"] == "limited"


def test_coordinator_retains_fuel_details_until_confirmation():
    draft = request().model_dump(mode="json")
    review = {"trip_request": draft, "estimated_total": 450, "fuel_estimate_status": "unavailable"}
    decision = _coordinator_decision({"ready": True, "trip_request": {"estimated_one_way_km": 12, "mileage_kmpl": 40,
                                     "fuel_price_per_litre": 100}}, {"draft": draft}, review)
    assert decision["trip_request"] is None
    assert decision["context"]["revision_pending"]
    assert "12 km" in decision["reply"]
    confirmed = _coordinator_decision({"ready": True, "confirm_revision": True}, decision["context"], review)
    assert confirmed["trip_request"]["estimated_one_way_km"] == 12
    assert confirmed["trip_request"]["mileage_kmpl"] == 40
    assert confirmed["trip_request"]["fuel_price_per_litre"] == 100
    assert confirmed["trip_request"]["budget"] == 500


def test_car_and_source_reported_price():
    trip = request().model_copy(update={"vehicle_mode": "car"})
    result = budget(trip, intercity_route={"distance_km": 60}, destination_research={
        "web_research": {"fuel_price_inr": {"amount": 102, "as_of": "2027-01-02"}}})["budget"]
    assert result["categories"]["fuel_estimate"] == 1020
    assert "source-reported" in result["breakdown"][1]["explanation"]
