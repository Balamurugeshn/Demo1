"""Personalization and chat-history regression tests (no external services)."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session, create_engine

from app.api import auth, routes
from app.main import app
from app.models import Account, ChatConversation


@pytest.fixture
def workspace(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    alice = Account(email="alice@example.com", name="Alice")
    bob = Account(email="bob@example.com", name="Bob")
    with Session(engine) as session:
        session.add(alice)
        session.add(bob)
        session.commit()
        session.refresh(alice)
        session.refresh(bob)
        session.expunge(alice)
        session.expunge(bob)
    monkeypatch.setattr(routes, "get_engine", lambda: engine)
    monkeypatch.setattr(auth, "get_engine", lambda: engine)
    app.dependency_overrides[auth.current_user] = lambda: alice
    try:
        yield TestClient(app), engine, alice, bob
    finally:
        app.dependency_overrides.pop(auth.current_user, None)
        engine.dispose()


def test_preferences_consent_and_model_whitelist(workspace):
    client, engine, alice, _ = workspace
    response = client.put("/api/auth/preferences", json={
        "language": "Tamil", "food_preference": "Vegetarian",
        "allergies": "peanut", "accessibility": "step-free",
        "share_sensitive": "no", "profile_setup": "completed",
    })
    assert response.status_code == 200
    assert response.json()["preferences"]["allergies"] == ""
    with Session(engine) as session:
        assert routes.traveler_profile(session.get(Account, alice.id)) == {
            "language": "Tamil", "food_preference": "Vegetarian"}
    response = client.put("/api/auth/preferences", json={
        "language": "Tamil", "allergies": "peanut",
        "share_sensitive": "yes", "profile_setup": "completed",
    })
    assert response.status_code == 200
    with Session(engine) as session:
        profile = routes.traveler_profile(session.get(Account, alice.id))
        assert profile["allergies"] == "peanut"
        assert "email" not in profile and "profile_setup" not in profile


def test_history_private_and_preserved(workspace, monkeypatch):
    client, engine, alice, bob = workspace
    messages = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"Turn {i}"} for i in range(40)]
    messages[-1]["trip_context"] = {"draft": {"destination": "Theni"}}
    own = ChatConversation(user_id=alice.id, messages=messages)
    other = ChatConversation(user_id=bob.id, messages=[{"role": "user", "content": "Private"}])
    with Session(engine) as session:
        session.add(own)
        session.add(other)
        session.commit()
        own_id, other_id = str(own.id), str(other.id)
    response = client.get("/api/chat/conversations")
    assert [item["id"] for item in response.json()] == [own_id]
    assert client.get(f"/api/chat/conversations/{other_id}").status_code == 404
    assert client.get(f"/api/chat/conversations/{uuid4()}").status_code == 404
    assert client.post("/api/chat/coordinator", json={
        "conversation_id": other_id, "messages": [{"role":"user","content":"hello"}]
    }).status_code == 404
    def reply(history, context, budget_review, traveler_profile):
        assert len(history) == 24
        assert context["draft"]["destination"] == "Theni"
        assert history[-1]["content"] == "Continue"
        return {"reply": "Sure", "context": context, "suggestions": ["Next"], "trip_request": None}
    monkeypatch.setattr(routes, "generate_coordinator_reply", reply)
    update = client.post("/api/chat/coordinator", json={
        "conversation_id": own_id, "messages": [{"role":"user","content":"Continue"}]
    })
    assert update.status_code == 200
    detail = client.get(f"/api/chat/conversations/{own_id}").json()
    assert len(detail["messages"]) == 42
    assert detail["messages"][0]["content"] == "Turn 0"
    assert detail["suggestions"] == ["Next"]
    assert "trip_context" not in detail["messages"][39]


def test_stream_links_saved_plan_to_owned_chat(workspace, monkeypatch):
    client, engine, alice, bob = workspace
    own = ChatConversation(user_id=alice.id, messages=[{"role":"user","content":"Plan my trip"}])
    other = ChatConversation(user_id=bob.id, messages=[])
    with Session(engine) as session:
        session.add(own)
        session.add(other)
        session.commit()
        own_id, other_id = str(own.id), str(other.id)
    payload = {"origin":"Chennai","destination":"Theni","start_date":"2027-01-05",
               "end_date":"2027-01-06","travelers":1,"budget":3000}
    assert client.post(f"/api/trips/plan/stream?conversation_id={other_id}",json=payload).status_code==404
    class Graph:
        async def astream(self, state, stream_mode):
            assert "traveler_profile" in state
            yield {"budget":{"budget":{"estimated_total":2000},"agent_status":{"budget":"completed"}}}
    monkeypatch.setattr(routes, "travel_graph", Graph())
    response = client.post(f"/api/trips/plan/stream?conversation_id={own_id}",json=payload)
    assert response.status_code == 200
    assert "event: result" in response.text
    detail = client.get(f"/api/chat/conversations/{own_id}").json()
    assert detail["plan_id"]
    assert detail["plan_request"]["destination"] == "Theni"
    assert client.get("/api/trips/"+detail["plan_id"]).status_code == 200
    assert detail["messages"][-1]["role"] == "assistant"


def test_busy_coordinator_retry_saves_one_turn(workspace, monkeypatch):
    from fastapi import HTTPException
    client, engine, alice, _ = workspace
    conversation = ChatConversation(user_id=alice.id, messages=[
        {"role": "assistant", "content": "Where are you starting from?"}
    ])
    with Session(engine) as session:
        session.add(conversation)
        session.commit()
        chat_id = str(conversation.id)

    def busy(*args, **kwargs):
        raise HTTPException(503, detail={"code": "model_busy", "message": "Try shortly."})
    monkeypatch.setattr(routes, "generate_coordinator_reply", busy)
    payload = {"conversation_id": chat_id, "messages": [{"role": "user", "content": "Chennai"}]}
    first = client.post("/api/chat/coordinator", json=payload)
    assert first.status_code == 503
    assert first.json()["detail"]["code"] == "model_busy"
    assert len(client.get(f"/api/chat/conversations/{chat_id}").json()["messages"]) == 1
    monkeypatch.setattr(routes, "generate_coordinator_reply", lambda *args, **kwargs:
                        {"reply": "Great!", "context": {}, "suggestions": [], "trip_request": None})
    assert client.post("/api/chat/coordinator", json=payload).status_code == 200
    messages = client.get(f"/api/chat/conversations/{chat_id}").json()["messages"]
    assert [item["content"] for item in messages] == ["Where are you starting from?", "Chennai", "Great!"]


def test_stream_propagates_busy_code_without_internal_detail(workspace, monkeypatch):
    from fastapi import HTTPException
    client, _, _, _ = workspace
    class BusyGraph:
        async def astream(self, state, stream_mode):
            raise HTTPException(503, detail={"code": "model_busy", "message": "Please try again."})
            yield {}
    monkeypatch.setattr(routes, "travel_graph", BusyGraph())
    payload = {"origin": "Chennai", "destination": "Theni", "start_date": "2027-01-05",
               "end_date": "2027-01-06", "travelers": 1, "budget": 3000}
    response = client.post("/api/trips/plan/stream", json=payload)
    assert response.status_code == 200
    assert 'event: error' in response.text and '"code": "model_busy"' in response.text
    assert 'event: result' not in response.text
