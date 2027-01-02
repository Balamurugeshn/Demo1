"""Gemini pressure must not leak provider errors or retry indefinitely."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fastapi import HTTPException
from google.genai import errors
from app.services import model


def provider_error(status):
    return errors.APIError(status, {"error": {"code": status, "message": "PRIVATE provider diagnostic"}})


class FakeClient:
    def __init__(self, outcomes):
        self.models = SimpleNamespace(generate_content=Mock(side_effect=outcomes))
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass


def test_transient_service_recovers_within_budget(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(model.time, "sleep", sleep)
    answer = object()
    client = FakeClient([provider_error(503), provider_error(503), answer])
    assert model._generate_content(client, model="test", contents="test") is answer
    assert client.models.generate_content.call_count == 3
    assert sleep.call_count == 2
    assert 1 <= sleep.call_args_list[0].args[0] <= 1.25
    assert 2 <= sleep.call_args_list[1].args[0] <= 2.25


@pytest.mark.parametrize("status,expected,code,attempts", [
    (503, 503, "model_busy", 3),
    (429, 429, "model_rate_limited", 1),
    (403, 503, "model_unavailable", 1),
    (400, 502, "model_error", 1),
])
def test_coordinator_returns_safe_errors(monkeypatch, status, expected, code, attempts):
    client = FakeClient([provider_error(status)] * 3)
    monkeypatch.setattr(model, "_client", lambda: client)
    monkeypatch.setattr(model.time, "sleep", Mock())
    with pytest.raises(HTTPException) as result:
        model.generate_coordinator_reply([{"role": "user", "content": "Chennai"}])
    assert result.value.status_code == expected
    assert result.value.detail["code"] == code
    assert "PRIVATE" not in result.value.detail["message"]
    assert client.models.generate_content.call_count == attempts


def test_itinerary_has_same_busy_contract(monkeypatch):
    client = FakeClient([provider_error(503)] * 3)
    monkeypatch.setattr(model, "_client", lambda: client)
    monkeypatch.setattr(model.time, "sleep", Mock())
    with pytest.raises(HTTPException) as result:
        model.generate_itinerary("Theni", "2027-01-03", "2027-01-04", 1, [], {})
    assert result.value.status_code == 503
    assert result.value.detail["code"] == "model_busy"
    assert client.models.generate_content.call_count == 3
