# Dealership Inventory Assistant

Manage inventory for several car dealerships in a web UI. Every change is saved to **MySQL** (source of truth) and indexed in a **vector database** (ChromaDB). A chatbot answers customer questions with retrieval-augmented generation, in **text mode** or **speech mode**.

## Architecture

```
Browser UI (app/static)
  ├─ Inventory / Dealerships admin  ──► FastAPI ──► InventoryService ──► MySQL   (source of truth)
  │                                                        └─────────► ChromaDB  (vector index)
  └─ Chatbot
       ├─ Text mode:   question ─────────────────────────────────────────┐
       └─ Speech mode: mic ─► faster-whisper (STT) ─► transcript ───────┤
                                                                         ▼
                              vector search (ChromaDB, filtered to available stock)
                                                                         ▼
                              re-load hits from MySQL (current price/status)
                                                                         ▼
                              Claude (prompt = verified listings + question)
                                                                         ▼
       answer text ◄────────────────────────────────────────────────────┘
       speech mode also: answer ─► gTTS (TTS) ─► audio playback
```

**Write flow.** `InventoryService` commits the change to MySQL, then upserts (or deletes) the matching vector. If the vector write fails, the MySQL change stays and the row is marked `vector_sync_status = failed`. `POST /api/sync/resync` repairs these.

**Read flow.** The vector index only proposes candidates. Each candidate is re-read from MySQL, and anything no longer `available` is dropped, so stale vectors can't produce wrong prices or sold cars.

## Setup

Requirements: Python 3.13, Docker (for MySQL).

```bash
# 1. MySQL
docker compose up -d mysql

# 2. Python deps (the project's .venv)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. Config
cp .env.example .env         # then fill in the values, e.g. ANTHROPIC_API_KEY
```

`.env` values (defaults in `app/config.py`):

| Key | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | MySQL URL | `mysql+pymysql://dealer:dealer@127.0.0.1:3306/dealership` |
| `ANTHROPIC_API_KEY` | Needed for chat answers | none |
| `LLM_MODEL` | Claude model | `claude-sonnet-5-5` |
| `EMBEDDING_PROVIDER` | `fastembed` (local ONNX) or `hash` (tests only) | `fastembed` |
| `EMBEDDING_MODEL` | fastembed model | `BAAI/bge-small-en-v1.5` |
| `CHROMA_PATH` | Vector DB directory | `./data/chroma` |
| `WHISPER_MODEL` | faster-whisper model size | `base.en` |
| `TTS_LANG` | gTTS language | `en` |

```bash
# 4. Seed 10 dealerships with 60 vehicles (writes MySQL and the vector index)
export $(grep -v '^#' .env | xargs)   # or set the variables another way
python -m scripts.seed                # add --force to wipe and reseed

# 5. Run
uvicorn app.main:app --reload
```

Open http://localhost:8000.

- **Inventory**: filter by dealership, status or search text. Add, edit or delete vehicles. Each row shows its vector sync status.
- **Dealerships**: add, edit or delete dealerships (deleting one removes its vehicles and their vectors).
- **Sync**: counts per sync status, and a resync button.
- **Assistant**: one chatbot with two modes.
  - **Text**: type a question.
  - **Speech**: press and hold the button, speak, release. The transcript is shown, the answer is shown and read aloud. Speech mode needs microphone permission, which browsers grant on `localhost`.
  - Both modes accept a dealership filter and a max-price filter.

## API

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/api/dealerships` | |
| PUT/DELETE | `/api/dealerships/{id}` | delete cascades to vehicles and vectors |
| GET/POST | `/api/vehicles` | query: `dealership_id`, `status`, `q` |
| PUT/DELETE | `/api/vehicles/{id}` | |
| GET | `/api/sync/status` | |
| POST | `/api/sync/resync` | re-indexes every vehicle from MySQL |
| POST | `/api/chat` | text mode: `{question, dealership_id?, max_price_usd?}` |
| POST | `/api/voice/chat` | speech mode: multipart `audio`, returns `transcript` + answer |
| POST | `/api/tts` | `{text}` → `audio/mpeg` |

## Tests

```bash
pytest
```

The tests use SQLite, the offline hash embedder and a fake LLM, so they need no MySQL or API key.

## Known limits / next steps

- **Price intent.** Vector search is semantic, so "under $20,000" is not a numeric filter. Use the max-price field for now. Parsing price phrases from questions is a natural next step.
- **Schema changes.** Tables are created with `create_all`. Add Alembic before changing the schema in a live database.
- **No auth.** The admin UI and API are open. Add authentication before exposing them beyond localhost.
- **Speech services.** gTTS needs internet access. faster-whisper runs locally, and its first run downloads the model.
