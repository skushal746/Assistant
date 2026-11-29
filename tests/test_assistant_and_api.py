from app.assistant import InventoryAssistant
from app.config import get_settings
from tests.conftest import vehicle_payload


def _assistant(session, vectors, llm):
    return InventoryAssistant(session, vectors, llm, model="test-model", top_k=5)


def test_answer_grounds_prompt_in_sql_rows(svc, session, vectors, dealers, llm):
    a, _ = dealers
    v = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000101", price_usd=21500))

    answer, vehicles = _assistant(session, vectors, llm).answer("Toyota Camry")

    assert answer == "Here is a match."
    assert [x.id for x in vehicles] == [v.id]
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "$21,500" in prompt and "Summit Auto" in prompt
    assert "Toyota Camry" in prompt


def test_stale_vector_is_dropped_when_sql_says_sold(svc, session, vectors, dealers, llm):
    a, _ = dealers
    v = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000102"))
    # Simulate a stale vector: change the row directly in SQL without re-indexing.
    v.status = "sold"
    session.commit()

    vehicles = _assistant(session, vectors, llm).retrieve("Toyota Camry")
    assert vehicles == []


def test_no_matches_skips_llm(session, vectors, llm):
    answer, vehicles = _assistant(session, vectors, llm).answer("Ferrari")
    assert vehicles == []
    assert "couldn't find" in answer
    assert llm.calls == []


def test_api_dealership_and_vehicle_crud(client):
    d = client.post("/api/dealerships", json={"name": "Summit Auto", "city": "Denver", "state": "CO"})
    assert d.status_code == 201
    dealer_id = d.json()["id"]

    v = client.post("/api/vehicles", json=vehicle_payload(dealer_id, "1HGCM82633A000201"))
    assert v.status_code == 201
    body = v.json()
    assert body["dealership_name"] == "Summit Auto"
    assert body["vector_sync_status"] == "synced"

    dup = client.post("/api/vehicles", json=vehicle_payload(dealer_id, "1HGCM82633A000201"))
    assert dup.status_code == 409

    listed = client.get(f"/api/vehicles?dealership_id={dealer_id}").json()
    assert len(listed) == 1

    upd = client.put(f"/api/vehicles/{body['id']}", json={"price_usd": 19999})
    assert upd.json()["price_usd"] == 19999

    assert client.get("/api/sync/status").json()["vector_index_count"] == 1
    assert client.delete(f"/api/vehicles/{body['id']}").status_code == 204
    assert client.get("/api/vehicles").json() == []


def test_api_text_chat(client, svc, dealers):
    a, _ = dealers
    svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000301"))
    r = client.post("/api/chat", json={"question": "Toyota Camry", "max_price_usd": 30000})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Here is a match."
    assert body["sources"][0]["dealership"] == "Summit Auto"


def test_api_voice_chat_returns_transcript(client, svc, dealers):
    a, _ = dealers
    svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000302"))
    r = client.post(
        "/api/voice/chat",
        files={"audio": ("q.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["transcript"] == "I am looking for a Toyota Camry"
    assert body["answer"] == "Here is a match."


def test_api_tts(client):
    r = client.post("/api/tts", json={"text": "Hello"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/mpeg"


def test_settings_defaults():
    assert get_settings().embedding_provider in ("fastembed", "hash")
