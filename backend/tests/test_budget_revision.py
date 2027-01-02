"""Regression tests for negotiated trip allowances."""
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.agents.graph import budget_agent
from app.schemas.trip import TripPlanRequest
from app.services.model import _coordinator_decision, generate_coordinator_reply


TRIP = {
    "origin": "Perungudi", "destination": "Vadapalani",
    "start_date": "2027-01-03", "end_date": "2027-01-03",
    "travelers": 1, "vehicle_mode": "motorcycle",
    "currency": "INR", "budget": 500,
}
DRAFT = TripPlanRequest.model_validate(TRIP).model_dump(mode="json")
REVIEW = {"estimated_total": 539, "categories": {"food_estimate": 350, "fuel_estimate": 89,
                                                 "miscellaneous_estimate": 100}}


class BudgetRevisionTests(unittest.IsolatedAsyncioTestCase):
    async def test_confirmed_food_edit_reaches_budget_agent(self):
        proposal = _coordinator_decision(
            {"reply": "Let's recalculate.", "ready": True, "budget_updates": {"food_total": 100}},
            {"draft": DRAFT}, REVIEW,
        )
        self.assertIsNone(proposal["trip_request"])
        self.assertTrue(proposal["context"]["revision_pending"])
        self.assertIn("₹100", proposal["reply"])
        self.assertIn("₹500", proposal["reply"])
        # The explicit confirmation option uses the stored draft, without a second model call.
        with patch("app.services.model._client") as model:
            confirmed = generate_coordinator_reply(
                [{"role": "user", "content": "Yes, update my plan"}], proposal["context"], REVIEW
            )
        model.assert_not_called()
        trip = TripPlanRequest.model_validate(confirmed["trip_request"])
        self.assertEqual(trip.budget, 500)
        self.assertEqual(trip.budget_preferences.food_total, 100)
        self.assertFalse(confirmed["context"]["revision_pending"])
        result = await budget_agent({
            "request": trip.model_dump(), "intercity_route": {"distance_km": 17},
            "routes": [], "agent_status": {},
        })
        budget = result["budget"]
        self.assertEqual(budget["categories"]["food_estimate"], 100)
        self.assertEqual(budget["categories"]["fuel_estimate"], 89)
        self.assertEqual(budget["estimated_total"], 289)
        self.assertTrue(budget["within_budget"])
        self.assertIn("as requested", budget["breakdown"][0]["explanation"])

    async def test_generic_reduction_does_not_restart_same_plan(self):
        decision = _coordinator_decision(
            {"ready": True, "confirm_revision": True, "trip_request": TRIP},
            {"draft": DRAFT}, REVIEW,
        )
        self.assertIsNone(decision["trip_request"])
        self.assertFalse(decision["context"]["revision_pending"])

    async def test_followup_edit_preserves_first_allowance_and_waits(self):
        first = _coordinator_decision({"budget_updates": {"food_total": 100}}, {"draft": DRAFT}, REVIEW)
        second = _coordinator_decision(
            {"ready": True, "confirm_revision": True, "budget_updates": {"miscellaneous_total": 50}},
            first["context"], REVIEW,
        )
        self.assertIsNone(second["trip_request"])
        self.assertEqual(second["context"]["preferences"]["food_total"], 100)
        self.assertEqual(second["context"]["preferences"]["miscellaneous_total"], 50)

    async def test_initial_budget_defaults_and_group_total(self):
        default = TripPlanRequest.model_validate(TRIP)
        result = await budget_agent({"request": default.model_dump(), "agent_status": {}})
        self.assertEqual(result["budget"]["categories"]["food_estimate"], 350)
        group = TripPlanRequest.model_validate({
            **TRIP, "travelers": 2, "end_date": "2027-01-04",
            "budget_preferences": {"food_total": 600, "miscellaneous_total": 0},
        })
        result = await budget_agent({"request": group.model_dump(), "agent_status": {}})
        self.assertEqual(result["budget"]["categories"]["food_estimate"], 600)
        self.assertEqual(result["budget"]["categories"]["miscellaneous_estimate"], 0)

    async def test_invalid_allowance_rejected(self):
        with self.assertRaises(ValidationError):
            TripPlanRequest.model_validate({**TRIP, "budget_preferences": {"food_total": -1}})
        decision = _coordinator_decision(
            {"ready": True, "budget_updates": {"food_total": -1}},
            {"draft": DRAFT}, REVIEW,
        )
        self.assertIsNone(decision["trip_request"])
        self.assertIsNone(decision["context"]["preferences"]["food_total"])

    async def test_initial_trip_can_start_with_explicit_allowance(self):
        decision = _coordinator_decision(
            {"ready": True, "trip_request": TRIP, "budget_updates": {"food_total": 100}},
            {}, None,
        )
        self.assertEqual(decision["trip_request"]["budget_preferences"]["food_total"], 100)

    async def test_confirmation_does_not_reset_allowance_when_model_omits_it(self):
        proposal = _coordinator_decision(
            {"budget_updates": {"food_total": 100}}, {"draft": DRAFT}, REVIEW,
        )
        response = _coordinator_decision(
            {"ready": True, "confirm_revision": True, "trip_request": TRIP, "budget_updates": {}},
            proposal["context"], REVIEW,
        )
        self.assertEqual(response["trip_request"]["budget_preferences"]["food_total"], 100)

    async def test_zero_override_and_default_reset(self):
        first = _coordinator_decision({"budget_updates": {"miscellaneous_total": 0}}, {"draft": DRAFT}, REVIEW)
        second = _coordinator_decision(
            {"budget_updates": {"miscellaneous_total": None}}, first["context"], REVIEW
        )
        self.assertIsNone(second["context"]["preferences"]["miscellaneous_total"])
        self.assertIsNone(second["trip_request"])
