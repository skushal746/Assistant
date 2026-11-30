import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

import anthropic
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.assistant import ListingAssistant
from app.config import get_settings
from app.db import create_db_engine, init_db, make_session_factory
from app.embeddings import build_embedder
from app.listing_service import ListingService, NotFoundError
from app.listing_types import LISTING_TYPES, ValidationError
from app.models import Listing
from app.schemas import (
    AttributeSpecOut,
    ChatRequest,
    ChatResponse,
    ListingIn,
    ListingOut,
    ListingTypeOut,
    ListingUpdate,
    OrganizationIn,
    OrganizationOut,
    OrganizationUpdate,
    SourceOut,
    TTSRequest,
    VoiceChatResponse,
)
from app.vector_store import ListingVectorStore
from app.voice import SpeechToText, TextToSpeech

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_db(engine)

    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.vectors = ListingVectorStore(
        settings.chroma_path,
        settings.chroma_collection,
        build_embedder(settings),
        host=settings.chroma_host,
        port=settings.chroma_port,
    )
    app.state.llm = anthropic.Anthropic(api_key=settings.anthropic_api_key) if settings.anthropic_api_key else None
    app.state.stt = SpeechToText(settings.whisper_model)
    app.state.tts = TextToSpeech(settings.tts_lang)
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(title="Listing Assistant", lifespan=lifespan)


@app.exception_handler(NotFoundError)
async def _not_found(request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ValidationError)
async def _validation(request: Request, exc: ValidationError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(IntegrityError)
async def _integrity(request: Request, exc: IntegrityError):
    return JSONResponse(
        status_code=409,
        content={"detail": "Duplicate: a listing with this reference already exists for this organization"},
    )


# ---------- dependencies ----------

def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_listing_service(request: Request, session: Session = Depends(get_session)) -> ListingService:
    return ListingService(session, request.app.state.vectors)


def get_assistant(request: Request, session: Session = Depends(get_session)) -> ListingAssistant:
    settings = get_settings()
    if request.app.state.llm is None:
        raise HTTPException(503, "ANTHROPIC_API_KEY is not configured")
    return ListingAssistant(
        session,
        request.app.state.vectors,
        request.app.state.llm,
        settings.llm_model,
        settings.retrieval_top_k,
        assistant_name=settings.assistant_name,
        domain_hint=settings.assistant_domain,
    )


# ---------- config and listing types ----------

@app.get("/api/config")
def config():
    return {"assistant_name": get_settings().assistant_name}


@app.get("/api/listing-types", response_model=list[ListingTypeOut])
def listing_types():
    return [
        ListingTypeOut(
            key=t.key,
            label=t.label,
            price_label=t.price_label,
            attributes=[
                AttributeSpecOut(name=a.name, label=a.label, kind=a.kind, required=a.required, choices=list(a.choices))
                for a in t.attributes
            ],
        )
        for t in LISTING_TYPES.values()
    ]


# ---------- organizations ----------

@app.get("/api/organizations", response_model=list[OrganizationOut])
def list_organizations(svc: ListingService = Depends(get_listing_service)):
    return svc.list_organizations()


@app.post("/api/organizations", response_model=OrganizationOut, status_code=201)
def create_organization(body: OrganizationIn, svc: ListingService = Depends(get_listing_service)):
    return svc.create_organization(body.model_dump())


@app.put("/api/organizations/{organization_id}", response_model=OrganizationOut)
def update_organization(
    organization_id: int, body: OrganizationUpdate, svc: ListingService = Depends(get_listing_service)
):
    return svc.update_organization(organization_id, body.model_dump(exclude_unset=True))


@app.delete("/api/organizations/{organization_id}", status_code=204)
def delete_organization(organization_id: int, svc: ListingService = Depends(get_listing_service)):
    svc.delete_organization(organization_id)
    return Response(status_code=204)


# ---------- listings ----------

def _listing_out(listing: Listing) -> ListingOut:
    return ListingOut.model_validate(listing)


@app.get("/api/listings", response_model=list[ListingOut])
def list_listings(
    organization_id: int | None = None,
    listing_type: str | None = None,
    status: str | None = None,
    q: str | None = None,
    svc: ListingService = Depends(get_listing_service),
):
    return [_listing_out(x) for x in svc.list_listings(organization_id, listing_type, status, q)]


@app.post("/api/listings", response_model=ListingOut, status_code=201)
def create_listing(body: ListingIn, svc: ListingService = Depends(get_listing_service)):
    return _listing_out(svc.create_listing(body.model_dump()))


@app.put("/api/listings/{listing_id}", response_model=ListingOut)
def update_listing(listing_id: int, body: ListingUpdate, svc: ListingService = Depends(get_listing_service)):
    return _listing_out(svc.update_listing(listing_id, body.model_dump(exclude_unset=True)))


@app.delete("/api/listings/{listing_id}", status_code=204)
def delete_listing(listing_id: int, svc: ListingService = Depends(get_listing_service)):
    svc.delete_listing(listing_id)
    return Response(status_code=204)


# ---------- sync ----------

@app.get("/api/sync/status")
def sync_status(svc: ListingService = Depends(get_listing_service)):
    return svc.sync_summary()


@app.post("/api/sync/resync")
def resync(svc: ListingService = Depends(get_listing_service)):
    return svc.resync_all()


# ---------- chatbot ----------

def _sources(listings: list[Listing]) -> list[SourceOut]:
    return [
        SourceOut(
            listing_id=x.id,
            title=x.title,
            listing_type=x.listing_type,
            organization=x.organization_name or "",
            price=x.price,
            currency=x.currency,
            status=x.status,
        )
        for x in listings
    ]


@app.post("/api/chat", response_model=ChatResponse)
def chat_text(body: ChatRequest, assistant: ListingAssistant = Depends(get_assistant)):
    """Text mode: the user types a question."""
    answer, listings = assistant.answer(body.question, body.organization_id, body.listing_type, body.max_price)
    return ChatResponse(answer=answer, sources=_sources(listings))


@app.post("/api/voice/chat", response_model=VoiceChatResponse)
async def chat_voice(
    request: Request,
    audio: UploadFile = File(...),
    organization_id: int | None = None,
    listing_type: str | None = None,
    max_price: int | None = None,
    assistant: ListingAssistant = Depends(get_assistant),
):
    """Speech mode, steps 1+2: transcribe the user's audio, then answer the transcript."""
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(400, "Empty audio upload")
    suffix = "." + (audio.filename or "clip.webm").rsplit(".", 1)[-1]
    transcript = request.app.state.stt.transcribe(audio_bytes, suffix=suffix)
    if not transcript:
        raise HTTPException(422, "Could not understand the audio")
    answer, listings = assistant.answer(transcript, organization_id, listing_type, max_price)
    return VoiceChatResponse(transcript=transcript, answer=answer, sources=_sources(listings))


@app.post("/api/tts")
def text_to_speech(body: TTSRequest, request: Request):
    """Speech mode, step 3: read the assistant's answer aloud."""
    mp3 = request.app.state.tts.synthesize(body.text)
    return Response(content=mp3, media_type="audio/mpeg")


