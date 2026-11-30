from types import SimpleNamespace

import pytest

from app.db import create_db_engine, init_db, make_session_factory
from app.embeddings import HashEmbedder
from app.listing_service import ListingService
from app.vector_store import ListingVectorStore


class FakeLLM:
    """Stands in for anthropic.Anthropic: records the prompt and returns a canned answer."""

    def __init__(self, reply="Here is a match."):
        self.reply = reply
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.reply)])


@pytest.fixture
def engine(tmp_path):
    eng = create_db_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session_factory(engine):
    return make_session_factory(engine)


@pytest.fixture
def vectors(tmp_path):
    return ListingVectorStore(str(tmp_path / "chroma"), "test_listings", HashEmbedder())


@pytest.fixture
def session(session_factory):
    with session_factory() as s:
        yield s


@pytest.fixture
def svc(session, vectors):
    return ListingService(session, vectors)


@pytest.fixture
def orgs(svc):
    a = svc.create_organization({"name": "Summit Auto", "city": "Denver", "state": "CO"})
    b = svc.create_organization({"name": "Maple Court", "city": "Seattle", "state": "WA"})
    return a, b


@pytest.fixture
def llm():
    return FakeLLM()


def vehicle_payload(organization_id, reference, **overrides):
    data = {
        "organization_id": organization_id,
        "listing_type": "vehicle",
        "reference": reference,
        "title": "2022 Toyota Camry",
        "price": 24000,
        "currency": "USD",
        "status": "available",
        "description": "Clean history.",
        "attributes": {
            "make": "Toyota",
            "model": "Camry",
            "year": 2022,
            "vin": reference,
            "body_type": "sedan",
            "fuel_type": "gasoline",
            "transmission": "automatic",
            "color": "White",
            "mileage": 12000,
            "condition": "used",
        },
    }
    data.update(overrides)
    return data


def apartment_payload(organization_id, reference, **overrides):
    data = {
        "organization_id": organization_id,
        "listing_type": "apartment",
        "reference": reference,
        "title": "2-bedroom apartment, unit 101",
        "price": 2400,
        "currency": "USD",
        "status": "available",
        "description": "Renovated kitchen.",
        "attributes": {
            "bedrooms": 2,
            "bathrooms": 1,
            "sqft": 900,
            "lease_term": "12 months",
            "pet_policy": "Cats and dogs allowed",
            "amenities": "Gym, parking",
        },
    }
    data.update(overrides)
    return data


@pytest.fixture
def client(session_factory, vectors, llm):
    """
    FastAPI test client wired to the SQLite session factory, hash embedder and fake LLM.
    The app lifespan is skipped (no MySQL, ChromaDB or API key needed); app.state is set directly.
    """
    from fastapi.testclient import TestClient

    import app.main as main_module

    class FakeSTT:
        def transcribe(self, audio_bytes, suffix=".webm"):
            return "I am looking for a Toyota Camry"

    class FakeTTS:
        def synthesize(self, text):
            return b"ID3fake-mp3"

    main_module.app.state.session_factory = session_factory
    main_module.app.state.vectors = vectors
    main_module.app.state.llm = llm
    main_module.app.state.stt = FakeSTT()
    main_module.app.state.tts = FakeTTS()
    yield TestClient(main_module.app)
