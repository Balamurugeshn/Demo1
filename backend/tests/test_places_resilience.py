"""Regression tests for temporary public map-service failures."""
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

from app.services import places


class OverpassTests(unittest.IsolatedAsyncioTestCase):
    async def test_primary_503_uses_fallback(self):
        calls = []
        def handler(request):
            calls.append(str(request.url))
            if str(request.url) == places.OVERPASS_URL:
                return httpx.Response(503)
            return httpx.Response(200, json={"elements": [{"id": 1}]})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(places.httpx, "AsyncClient", return_value=client), patch.object(
            places.asyncio, "sleep", new=AsyncMock()
        ):
            self.assertEqual(await places._fetch_overpass("test"), [{"id": 1}])
        self.assertEqual(calls, [places.OVERPASS_URL, places.OVERPASS_FALLBACK_URL])

    async def test_rate_limit_is_not_bypassed(self):
        calls = []
        def handler(request):
            calls.append(str(request.url))
            return httpx.Response(429)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(places.httpx, "AsyncClient", return_value=client):
            with self.assertRaises(HTTPException) as caught:
                await places._fetch_overpass("test")
        self.assertEqual(caught.exception.status_code, 502)
        self.assertEqual(calls, [places.OVERPASS_URL])

    async def test_both_endpoints_fail(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(503)
        ))
        with patch.object(places.httpx, "AsyncClient", return_value=client), patch.object(
            places.asyncio, "sleep", new=AsyncMock()
        ):
            with self.assertRaises(HTTPException) as caught:
                await places._fetch_overpass("test")
        self.assertEqual(caught.exception.status_code, 502)

    async def test_incomplete_json_uses_fallback(self):
        calls = []
        def handler(request):
            calls.append(str(request.url))
            if len(calls) == 1:
                return httpx.Response(200, json={"elements": [], "remark": "Runtime error"})
            return httpx.Response(200, json={"elements": []})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(places.httpx, "AsyncClient", return_value=client), patch.object(
            places.asyncio, "sleep", new=AsyncMock()
        ):
            self.assertEqual(await places._fetch_overpass("test"), [])
        self.assertEqual(len(calls), 2)

    async def test_attraction_cache_preserves_unknown_fee(self):
        places._attraction_cache.clear()
        lookup = AsyncMock(return_value={"latitude": 13.0, "longitude": 80.2})
        fetch = AsyncMock(return_value=[{"lat": 13.0, "lon": 80.2,
                                       "tags": {"name": "Example Museum", "tourism": "museum"}}])
        try:
            with patch.object(places, "search_city", lookup), patch.object(places, "_fetch_overpass", fetch):
                first = await places.search_attractions("Example")
                second = await places.search_attractions("example")
            self.assertEqual(first, second)
            self.assertIsNone(first[0]["fee"])
            fetch.assert_awaited_once()
            self.assertIn("around:10000", fetch.call_args.args[0])
        finally:
            places._attraction_cache.clear()


class WorkflowFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_research_failure_still_returns_route_and_partial_budget(self):
        from app.agents import graph

        state = {"request": {
            "origin": "Perungudi", "destination": "Vadapalani",
            "start_date": date(2027, 1, 3), "end_date": date(2027, 1, 3),
            "travelers": 1, "vehicle_mode": "motorcycle", "currency": "INR", "budget": 500,
        }, "agent_status": {"coordinator": "completed"}, "notes": []}
        with patch.object(graph, "search_attractions", new=AsyncMock(
            side_effect=HTTPException(status_code=502, detail="Overpass unavailable")
        )), patch.object(graph, "search_city", new=AsyncMock(return_value={
            "latitude": 13.0, "longitude": 80.2
        })), patch.object(graph, "get_route", new=AsyncMock(return_value={"distance_km": 12})), patch.object(
            graph, "generate_itinerary"
        ) as model:
            state.update(await graph.destination_research_agent(state))
            state.update(await graph.itinerary_agent(state))
            state.update(await graph.budget_agent(state))
        model.assert_not_called()
        self.assertEqual(state["agent_status"]["destination"], "unavailable")
        self.assertEqual(state["agent_status"]["budget"], "completed")
        self.assertEqual(state["itinerary"][0]["activities"], [])
        self.assertEqual(state["budget"]["estimated_total"], 513)
        self.assertEqual(state["budget"]["destination_research_summary"]["status"], "unavailable")
        self.assertTrue(any("partial estimate" in note for note in state["budget"]["assumptions"]))
