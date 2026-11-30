from app.assistant import ListingAssistant
from app.config import get_settings
from tests.conftest import apartment_payload, vehicle_payload


def _assistant(session, vectors, llm, **kwargs):
    return ListingAssistant(session, vectors, llm, model="test-model", top_k=5, **kwargs)


def test_answer_grounds_prompt_in_sql_rows(svc, session, vectors, orgs, llm):
    a, _ = orgs
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000101", price=21500))

    answer, listings = _assistant(session, vectors, llm).answer("Toyota Camry")

    assert answer == "Here is a match."
    assert [x.id for x in listings] == [listing.id]
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "21,500" in prompt and "Summit Auto" in prompt and "Toyota" in prompt


def test_system_prompt_uses_configured_persona(session, vectors, llm):
    assistant = _assistant(
        session, vectors, llm, assistant_name="Ava", domain_hint="Helps renters find homes."
    )
    prompt = assistant.system_prompt()
    assert "You are Ava" in prompt
    assert "Helps renters find homes." in prompt


def test_apartment_question_is_grounded_in_apartment_listing(svc, session, vectors, orgs, llm):
    a, _ = orgs
    unit = svc.create_listing(apartment_payload(a.id, "UNIT-H1"))

    answer, listings = _assistant(session, vectors, llm).answer("two bedroom apartment that allows cats")

    assert [x.id for x in listings] == [unit.id]
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "Monthly rent: USD 2,400" in prompt
    assert "Pet policy: Cats and dogs allowed" in prompt


def test_stale_vector_is_dropped_when_sql_says_unavailable(svc, session, vectors, orgs, llm):
    a, _ = orgs
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000102"))
    # Simulate a stale vector: change the row directly in SQL without re-indexing.
    listing.status = "unavailable"
    session.commit()

    assert _assistant(session, vectors, llm).retrieve("Toyota Camry") == []


def test_no_matches_skips_llm(session, vectors, llm):
    answer, listings = _assistant(session, vectors, llm).answer("Ferrari")
    assert listings == []
    assert "couldn't find" in answer
    assert llm.calls == []


def test_api_organization_and_listing_crud(client):
    org = client.post("/api/organizations", json={"name": "Summit Auto", "city": "Denver", "state": "CO"})
    assert org.status_code == 201
    org_id = org.json()["id"]

    created = client.post("/api/listings", json=vehicle_payload(org_id, "VIN00000000000201"))
    assert created.status_code == 201
    body = created.json()
    assert body["organization_name"] == "Summit Auto"
    assert body["vector_sync_status"] == "synced"
    assert body["attributes"]["make"] == "Toyota"

    duplicate = client.post("/api/listings", json=vehicle_payload(org_id, "VIN00000000000201"))
    assert duplicate.status_code == 409

    assert len(client.get(f"/api/listings?organization_id={org_id}").json()) == 1
    assert len(client.get("/api/listings?listing_type=apartment").json()) == 0

    updated = client.put(f"/api/listings/{body['id']}", json={"price": 19999})
    assert updated.json()["price"] == 19999

    assert client.get("/api/sync/status").json()["vector_index_count"] == 1
    assert client.delete(f"/api/listings/{body['id']}").status_code == 204
    assert client.get("/api/listings").json() == []


def test_api_rejects_invalid_attributes_with_422(client):
    org_id = client.post("/api/organizations", json={"name": "Maple", "city": "Denver", "state": "CO"}).json()["id"]
    bad = client.post("/api/listings", json=apartment_payload(org_id, "UNIT-API-1", attributes={"bathrooms": 1}))
    assert bad.status_code == 422
    assert "Bedrooms is required" in bad.json()["detail"]


def test_api_unknown_organization_is_404(client):
    assert client.put("/api/organizations/999", json={"name": "X"}).status_code == 404


def test_api_listing_types_describe_attributes(client):
    types = {t["key"]: t for t in client.get("/api/listing-types").json()}
    assert {"generic", "vehicle", "apartment"} <= set(types)
    apartment_attrs = {a["name"]: a for a in types["apartment"]["attributes"]}
    assert apartment_attrs["bedrooms"]["kind"] == "number"
    assert apartment_attrs["bedrooms"]["required"] is True
    assert "12 months" in apartment_attrs["lease_term"]["choices"]


def test_api_config_returns_assistant_name(client):
    assert client.get("/api/config").json() == {"assistant_name": get_settings().assistant_name}


def test_api_text_chat_with_type_filter(client, svc, orgs):
    a, _ = orgs
    svc.create_listing(apartment_payload(a.id, "UNIT-API-2"))
    svc.create_listing(vehicle_payload(a.id, "VIN00000000000301"))

    r = client.post("/api/chat", json={"question": "two bedroom", "listing_type": "apartment"})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Here is a match."
    assert [s["listing_type"] for s in body["sources"]] == ["apartment"]
    assert body["sources"][0]["organization"] == "Summit Auto"


def test_api_voice_chat_returns_transcript(client, svc, orgs):
    a, _ = orgs
    svc.create_listing(vehicle_payload(a.id, "VIN00000000000302"))
    r = client.post("/api/voice/chat", files={"audio": ("q.webm", b"fake-audio-bytes", "audio/webm")})
    assert r.status_code == 200
    body = r.json()
    assert body["transcript"] == "I am looking for a Toyota Camry"
    assert body["answer"] == "Here is a match."


def test_api_tts(client):
    r = client.post("/api/tts", json={"text": "Hello"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/mpeg"
