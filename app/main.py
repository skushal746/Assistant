import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

import anthropic
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.assistant import InventoryAssistant
from app.config import get_settings
from app.db import create_db_engine, init_db, make_session_factory
from app.embeddings import build_embedder
from app.inventory_service import InventoryService, NotFoundError
from app.models import Dealership, Vehicle
from app.schemas import (
    ChatRequest,
    ChatResponse,
    DealershipIn,
    DealershipOut,
    DealershipUpdate,
    SourceOut,
    TTSRequest,
    VehicleIn,
    VehicleOut,
    VehicleUpdate,
    VoiceChatResponse,
)
from app.vector_store import VehicleVectorStore
from app.voice import SpeechToText, TextToSpeech

logging.basicConfig(level=logging.INFO)
STATIC_DIR = "app/static"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_db(engine)

    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.vectors = VehicleVectorStore(
        settings.chroma_path, settings.chroma_collection, build_embedder(settings)
    )
    app.state.llm = anthropic.Anthropic(api_key=settings.anthropic_api_key) if settings.anthropic_api_key else None
    app.state.stt = SpeechToText(settings.whisper_model)
    app.state.tts = TextToSpeech(settings.tts_lang)
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(title="Dealership Inventory Assistant", lifespan=lifespan)


# ---------- dependencies ----------

def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_inventory(request: Request, session: Session = Depends(get_session)) -> InventoryService:
    return InventoryService(session, request.app.state.vectors)


def get_assistant(request: Request, session: Session = Depends(get_session)) -> InventoryAssistant:
    settings = get_settings()
    if request.app.state.llm is None:
        raise HTTPException(503, "ANTHROPIC_API_KEY is not configured")
    return InventoryAssistant(
        session, request.app.state.vectors, request.app.state.llm, settings.llm_model, settings.retrieval_top_k
    )


def _not_found(exc: NotFoundError) -> HTTPException:
    return HTTPException(404, str(exc))


def _vehicle_out(v: Vehicle) -> VehicleOut:
    return VehicleOut.model_validate(v)


# ---------- dealerships ----------

@app.get("/api/dealerships", response_model=list[DealershipOut])
def list_dealerships(svc: InventoryService = Depends(get_inventory)):
    return svc.list_dealerships()


@app.post("/api/dealerships", response_model=DealershipOut, status_code=201)
def create_dealership(body: DealershipIn, svc: InventoryService = Depends(get_inventory)):
    return svc.create_dealership(body.model_dump())


@app.put("/api/dealerships/{dealership_id}", response_model=DealershipOut)
def update_dealership(dealership_id: int, body: DealershipUpdate, svc: InventoryService = Depends(get_inventory)):
    try:
        return svc.update_dealership(dealership_id, body.model_dump(exclude_unset=True))
    except NotFoundError as exc:
        raise _not_found(exc)


@app.delete("/api/dealerships/{dealership_id}", status_code=204)
def delete_dealership(dealership_id: int, svc: InventoryService = Depends(get_inventory)):
    try:
        svc.delete_dealership(dealership_id)
    except NotFoundError as exc:
        raise _not_found(exc)
    return Response(status_code=204)


# ---------- vehicles ----------

@app.get("/api/vehicles", response_model=list[VehicleOut])
def list_vehicles(
    dealership_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    svc: InventoryService = Depends(get_inventory),
):
    return [_vehicle_out(v) for v in svc.list_vehicles(dealership_id, status, q)]


@app.post("/api/vehicles", response_model=VehicleOut, status_code=201)
def create_vehicle(body: VehicleIn, svc: InventoryService = Depends(get_inventory)):
    try:
        return _vehicle_out(svc.create_vehicle(body.model_dump()))
    except NotFoundError as exc:
        raise _not_found(exc)
    except IntegrityError:
        raise HTTPException(409, "A vehicle with this VIN already exists")


@app.put("/api/vehicles/{vehicle_id}", response_model=VehicleOut)
def update_vehicle(vehicle_id: int, body: VehicleUpdate, svc: InventoryService = Depends(get_inventory)):
    try:
        return _vehicle_out(svc.update_vehicle(vehicle_id, body.model_dump(exclude_unset=True)))
    except NotFoundError as exc:
        raise _not_found(exc)
    except IntegrityError:
        raise HTTPException(409, "A vehicle with this VIN already exists")


@app.delete("/api/vehicles/{vehicle_id}", status_code=204)
def delete_vehicle(vehicle_id: int, svc: InventoryService = Depends(get_inventory)):
    try:
        svc.delete_vehicle(vehicle_id)
    except NotFoundError as exc:
        raise _not_found(exc)
    return Response(status_code=204)


# ---------- sync ----------

@app.get("/api/sync/status")
def sync_status(svc: InventoryService = Depends(get_inventory)):
    return svc.sync_summary()


@app.post("/api/sync/resync")
def resync(svc: InventoryService = Depends(get_inventory)):
    return svc.resync_all()


# ---------- chatbot ----------

def _sources(vehicles: list[Vehicle]) -> list[SourceOut]:
    return [
        SourceOut(
            vehicle_id=v.id,
            title=f"{v.year} {v.make} {v.model}" + (f" {v.trim}" if v.trim else ""),
            dealership=v.dealership_name or "",
            price_usd=v.price_usd,
            status=v.status,
        )
        for v in vehicles
    ]


@app.post("/api/chat", response_model=ChatResponse)
def chat_text(body: ChatRequest, assistant: InventoryAssistant = Depends(get_assistant)):
    """Text mode: the customer types a question."""
    answer, vehicles = assistant.answer(body.question, body.dealership_id, body.max_price_usd)
    return ChatResponse(answer=answer, sources=_sources(vehicles))


@app.post("/api/voice/chat", response_model=VoiceChatResponse)
async def chat_voice(
    request: Request,
    audio: UploadFile = File(...),
    dealership_id: int | None = None,
    max_price_usd: int | None = None,
    assistant: InventoryAssistant = Depends(get_assistant),
):
    """Speech mode, step 1+2: transcribe the customer's audio, then answer the transcript."""
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(400, "Empty audio upload")
    suffix = "." + (audio.filename or "clip.webm").rsplit(".", 1)[-1]
    transcript = request.app.state.stt.transcribe(audio_bytes, suffix=suffix)
    if not transcript:
        raise HTTPException(422, "Could not understand the audio")
    answer, vehicles = assistant.answer(transcript, dealership_id, max_price_usd)
    return VoiceChatResponse(transcript=transcript, answer=answer, sources=_sources(vehicles))


@app.post("/api/tts")
def text_to_speech(body: TTSRequest, request: Request):
    """Speech mode, step 3: read the assistant's answer aloud."""
    mp3 = request.app.state.tts.synthesize(body.text)
    return Response(content=mp3, media_type="audio/mpeg")


# ---------- UI ----------

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(f"{STATIC_DIR}/index.html")
