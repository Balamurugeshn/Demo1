"""Verify small provider fallbacks and travel-result privacy without live API calls."""
import asyncio
from datetime import date
from unittest.mock import AsyncMock

import httpx
from fastapi import HTTPException

from app.agents import graph
from app.api import routes
from app.models import Account
from app.services import places, weather


def test_weather_uses_cached_map_coordinates_when_name_not_found(monkeypatch):
    today = date.today()
    class Client:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        async def get(self, url, params):
            if url == weather.GEOCODING_URL:
                return httpx.Response(200, request=httpx.Request("GET", url), json={"results": []})
            assert params["latitude"] == 13.05
            assert params["longitude"] == 80.21
            return httpx.Response(200, request=httpx.Request("GET", url), json={
                "daily": {"time": [today.isoformat()], "temperature_2m_max": [29],
                          "temperature_2m_min": [21]},
                "timezone": "Asia/Kolkata",
            })
    monkeypatch.setattr(weather.httpx, "AsyncClient", lambda **kwargs: Client())
    fallback = AsyncMock(return_value={"name": "Mapped Temple", "latitude": 13.05, "longitude": 80.21})
    monkeypatch.setattr(weather, "search_city", fallback)
    result = asyncio.run(weather.get_weather_forecast("Mapped Temple", today, today))
    fallback.assert_awaited_once_with("Mapped Temple")
    assert result["forecast"][0]["temperature_max_c"] == 29


def test_named_attraction_fallback_does_not_claim_full_research(monkeypatch):
    async def failed_search(*args, **kwargs):
        raise HTTPException(502, "Attraction search unavailable")
    async def location(name):
        if name == "Mapped Temple":
            return {"name": name, "latitude": 13.05, "longitude": 80.21,
                    "attraction_category": "place_of_worship"}
        return {"name": name, "latitude": 13.02, "longitude": 80.24, "attraction_category": None}
    monkeypatch.setattr(graph, "search_attractions", failed_search)
    monkeypatch.setattr(graph, "search_city", location)
    monkeypatch.setattr(graph, "get_route", AsyncMock(return_value={"distance_km": 8}))
    monkeypatch.setattr(graph, "research_web", lambda *args: {"status": "disabled"})
    state = {"request": {"origin": "Starting City", "destination": "Mapped Temple"}, "agent_status": {}}
    result = asyncio.run(graph.destination_research_agent(state))
    assert result["places"][0]["name"] == "Mapped Temple"
    assert result["places"][0]["verification"] == "mapped_destination"
    assert result["agent_status"]["destination"] == "unavailable"
    assert result["intercity_route"]["distance_km"] == 8
    assert places._location_attraction_category({"category": "place", "type": "city"}) is None


def test_public_plan_removes_search_logs_but_keeps_sources():
    traveler = Account(name="Test", email="user@example.com")
    admin = Account(name="Admin", email="admin@example.com", role="admin")
    research = {"places_found": 2, "web_research": {"status": "grounded",
                "search_queries": ["internal query"], "summary": "internal excerpts",
                "sources": [{"title": "Official tourism", "url": "https://example.com"}]}}
    plan = {"destination_research": research, "agent_status": {"budget": "completed"}}
    visible = routes.saved_plan_for_user(plan, traveler)
    assert "agent_status" not in visible
    assert visible["destination_research"]["web_research"] == {
        "status": "grounded", "sources": research["web_research"]["sources"]}
    assert "search_queries" in routes.public_destination_research(research, admin)["web_research"]
    assert "search_queries" in research["web_research"]
