"""Travel corridor and grounded-price regression checks; no external network calls."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.agents import graph
from app.services import journey_research, web_research


class RouteResearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_corridor_filters_far_and_endpoint_places(self):
        path = [[10.0, 78.0], [10.0, 78.4], [10.0, 79.0]]
        def element(name, lat, lon):
            return {"lat": lat, "lon": lon, "tags": {"name": name, "amenity": "place_of_worship", "wikidata": "Q1"}}
        elements = [element("Intermediate temple", 10.01, 78.4),
                    element("Far attraction", 10.5, 78.4),
                    element("Origin temple", 10.0, 78.0)]
        with patch.object(journey_research, "_fetch_overpass", new=AsyncMock(return_value=elements)):
            result = await journey_research.search_route_attractions(path, 110)
        self.assertEqual([p["name"] for p in result], ["Intermediate temple"])
        self.assertLess(result[0]["distance_from_route_km"], 2)

    async def test_short_routes_skip_corridor_search(self):
        with patch.object(journey_research, "_fetch_overpass", new=AsyncMock()) as fetch:
            self.assertEqual(await journey_research.search_route_attractions([[10, 78], [10, 78.1]], 12), [])
        fetch.assert_not_called()

    async def test_selected_stop_adds_outbound_distance_without_double_counting(self):
        stop = {"name": "Temple", "category": "place_of_worship", "latitude": 10.0, "longitude": 78.4,
                "stop_type": "en_route", "route_progress": .4}
        request = {"origin": "Origin", "destination": "Destination", "travelers": 1,
                   "start_date": date(2027, 1, 3), "end_date": date(2027, 1, 5),
                   "budget": 5000, "currency": "INR", "vehicle_mode": "motorcycle"}
        state = {"request": request, "places": [stop], "agent_status": {},
                 "intercity_route": {"distance_km": 100},
                 "route_endpoints": {"origin": [10, 78], "destination": [10, 79]}}
        itinerary = [{"day_number": 1, "activities": [{"place": "Temple"}]}]
        with patch.object(graph, "generate_itinerary", return_value=itinerary), patch.object(
            graph, "get_route", new=AsyncMock(side_effect=[{"distance_km": 50}, {"distance_km": 60}])
        ) as route:
            state.update(await graph.itinerary_agent(state))
        self.assertEqual(route.await_count, 2)
        self.assertEqual(state["intercity_route"]["outbound_distance_km"], 110)
        state.update(await graph.budget_agent(state))
        self.assertEqual(state["budget"]["estimated_distance_km"], 210)


class GroundedPriceTests(unittest.IsolatedAsyncioTestCase):
    def test_only_dated_supported_prices_are_used(self):
        chunk = SimpleNamespace(web=SimpleNamespace(uri="https://example.org/prices", title="Published price"))
        support = SimpleNamespace(segment=SimpleNamespace(text="FUEL | 110 | 2027-01-01\nENTRY | Temple | 50 | 2027-01-01"), grounding_chunk_indices=[0])
        meta = SimpleNamespace(grounding_chunks=[chunk], grounding_supports=[support])
        response = SimpleNamespace(candidates=[SimpleNamespace(grounding_metadata=meta)], text="Fuel information")
        result = web_research.grounded_findings(response, date(2027, 1, 2), {"Temple"})
        self.assertEqual(result["fuel_price_inr"]["amount"], 110)
        self.assertEqual(result["entry_fees_inr"]["Temple"]["amount"], 50)
        meta.grounding_supports = []
        result = web_research.grounded_findings(response, date(2027, 1, 2), {"Temple"})
        self.assertIsNone(result["fuel_price_inr"])
        self.assertEqual(result["entry_fees_inr"], {})

    async def test_budget_uses_grounded_rate_and_only_selected_entry_fee(self):
        state = {"request": {"start_date": date(2027, 1, 3), "end_date": date(2027, 1, 3),
                             "travelers": 2, "budget": 5000, "currency": "INR", "vehicle_mode": "motorcycle"},
                 "intercity_route": {"distance_km": 20}, "agent_status": {},
                 "places": [{"name": "Temple"}, {"name": "Unselected"}],
                 "itinerary": [{"activities": [{"place": "Temple"}]}],
                 "destination_research": {"web_research": {
                     "status": "grounded", "fuel_price_inr": {"amount": 110, "as_of": "2027-01-01"},
                     "entry_fees_inr": {"Temple": {"amount": 50}, "Unselected": {"amount": 100}}}}}
        result = await graph.budget_agent(state)
        self.assertEqual(result["budget"]["categories"]["fuel_estimate"], 110)
        self.assertEqual(result["budget"]["categories"]["activities_estimate"], 100)
