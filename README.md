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

## Improvements

### 1. Split each part into its own Docker container

Today the app is one Python process that talks to MySQL in Docker and keeps ChromaDB as local files. The first improvement is to run every part as its own container, orchestrated by one `docker-compose.yml`:

| Service | Container role | Notes |
|---|---|---|
| `mysql` | Relational database | Already a container. Add it to the shared network with a healthcheck. |
| `chroma` | Vector database | Run ChromaDB in server mode and have the backend connect over HTTP, instead of an embedded client writing to `data/chroma/`. Persist it with a named volume. |
| `backend` | FastAPI API and business logic | Built from a `Dockerfile`. Reaches MySQL and Chroma by service name. Keeps the embedding and Whisper model caches in a volume so they aren't re-downloaded on rebuild. |
| `frontend` | Static UI and reverse proxy | An nginx container that serves `app/static/` and proxies `/api` to `backend`, so the browser stays on one origin and no CORS setup is needed. |

**Why this first:** each part then has its own lifecycle. The database and vector store keep their data in volumes, the backend can be rebuilt or scaled without touching data, and the UI can change without restarting the API.

**What changes:**
- Add a `Dockerfile` for the backend and one for the frontend (nginx).
- Add `chroma` to `docker-compose.yml` and switch `app/vector_store.py` from `chromadb.PersistentClient` to `chromadb.HttpClient`.
- Use container hostnames (`mysql`, `chroma`) for the backend's connection settings. Keep `127.0.0.1` for local runs outside Docker, through separate env values.
- Make the backend wait for the MySQL and Chroma healthchecks before starting.
- Run the seed as a one-off job (`docker compose run --rm backend python -m scripts.seed`) rather than on every start.
- Pass `ANTHROPIC_API_KEY` from `.env` through compose, and keep it out of the image.

**Open decisions:**
- Keep the UI as vanilla JS behind nginx, or move to a framework such as React or Vite?
- Default `docker compose up` to a dev setup with hot reload, or a production-style build?
- Browser microphone access needs `localhost` or HTTPS, so speech mode won't work when the UI is reached over a plain LAN IP.

### 2. Import listings from any website

Today the only way to get data in is the admin UI or the seed script. The second improvement is an import pipeline that loads listings from a website, whether it is a car dealership or an apartment leasing site, into MySQL and the vector index in one step.

**Generalize the data model first.** The schema is built around vehicles and dealerships. Apartments need different fields (bedrooms, bathrooms, sq ft, lease terms, pet policy, amenities). Two options:
- **Separate tables per listing type** (`vehicles`, `apartment_units`). Typed and easy to query, but every new vertical needs new code.
- **One `listings` table** with a `listing_type` column, shared core fields (title, price, location, status, source URL) and an `attributes` JSON column for type-specific fields. More flexible, and the vector text can be built from any listing type.

I'd recommend the second option, with a per-type schema registry that validates the JSON attributes.

**Pipeline stages:**
1. **Fetch.** Download a page or feed. Supported sources: a CSV/JSON file upload, a standard dealer or property feed URL, or a crawl of a listing index page.
2. **Extract.** Turn the raw content into structured records. Feeds and files map columns directly. HTML pages use a per-site extractor (CSS selectors or a parser). For sites with no stable markup, an LLM can extract fields into the type's schema, with validation afterwards.
3. **Normalize and validate.** Coerce prices and dates, map statuses (for example "Available Now" → `available`), reject records missing required fields, and flag suspicious values.
4. **Upsert.** Match records on a stable key (source URL plus external ID, or VIN for vehicles) so re-imports update existing listings rather than duplicating them. Records that disappear from the source are marked `sold` or `unavailable`, not deleted.
5. **Index.** Write through `InventoryService`, so each imported listing lands in MySQL and the vector index, and failures are tracked the same way as manual edits.
6. **Report.** Each run is stored as an import job with counts (created, updated, skipped, failed) and per-row errors.

**What it adds to the app:**
- An **Imports** tab in the UI: choose a source type, paste a URL or upload a file, preview the parsed rows, then run the import. Past jobs and their errors are listed.
- Import sources saved per dealership or property, with an optional schedule for repeat imports.
- API endpoints such as `POST /api/imports` and `GET /api/imports/{id}`.

**Constraints to plan for:**
- **Permission and terms.** Only import from sites you own, have permission to use, or that publish a feed for this purpose. Check `robots.txt` and the terms of service before any crawl, and throttle requests.
- **Site changes.** HTML extractors break when a site redesigns. Store the extractor per source, log extraction failures clearly, and prefer feeds when they are available.
- **Cost and speed.** LLM-based extraction costs money per page and is slower than selectors, so use it only where selectors aren't practical. Cache raw pages so an extractor can be fixed and re-run without refetching.
- **Data quality.** Imported prices and availability can be stale or wrong. Keep the source URL and last-imported time on every listing so staff can check them.

**Open decisions:**
- Which sources come first: CSV/JSON uploads, feeds, or HTML scraping? Uploads and feeds are the safest starting point.
- Should the apartment type be added now, or after the generic pipeline works with vehicles?
- Should imports run on demand only, or on a schedule?

### 3. Guarantee that imported data reaches both MySQL and the vector database

Improvement 2 adds an indexing step, but it doesn't say how to keep the two stores consistent when thousands of rows are imported at once. Today a single manual edit is written to MySQL, then indexed, and a failed index is marked `failed`. That approach doesn't scale to bulk imports, and a failure partway through a 5,000-row import would leave the stores out of step. This improvement makes every import write to both stores reliably.

**Approach: transactional outbox.**
1. Each import batch writes its listing rows to MySQL and, in the same transaction, writes one `index_outbox` row per changed listing (`listing_id`, `operation` = `upsert` | `delete`, `status`, `attempts`, `last_error`).
2. A separate indexer worker reads pending outbox rows in batches, builds the vector text, embeds the batch in one call, upserts into the vector database, and marks the rows `done`.
3. Failed rows are retried with backoff. After a set number of attempts they are marked `dead` and show up in the Imports tab for review.

Because the outbox row is committed with the listing, a crash between the two writes can't lose an index update. The worker can be restarted safely at any point.

**Why this fits the container split:** the indexer is a fifth service (or a second process in the backend image) that talks to MySQL and `chroma`. It can be scaled or restarted without touching the API, and imports never block on the vector database being up.

**Details that matter for bulk imports:**
- **Batching.** Embed and upsert in batches (for example 64–256 listings per call). Per-row calls are the main throughput bottleneck.
- **Idempotent writes.** Vector IDs are derived from the listing's primary key, so retries overwrite rather than duplicate.
- **Coalescing.** If a listing is updated several times before the worker runs, keep one outbox row and index the latest state, not each intermediate version.
- **Deletes and status changes.** A listing marked `sold` stays indexed but is filtered out at query time, as today. Hard deletes write a `delete` outbox row so the vector is removed.
- **Re-embedding.** Changing the embedding model requires re-indexing every listing. Store the embedding model name with each outbox entry, or keep a version in the vector collection name, so old and new vectors aren't mixed.

**Verification:**
- A reconciliation job compares the MySQL listing IDs with the vector IDs and reports or repairs mismatches. Run it after each large import and on a schedule.
- Each import job report shows counts for MySQL writes, vector upserts, and dead letters, so a partial failure is visible rather than silent.

**Open decisions:**
- Should the outbox live in MySQL (simple, transactional, one database to back up) or should a message queue such as Redis or RabbitMQ be added? MySQL is the simpler starting point.
- Should the indexer run inside the backend container or as its own service? I'd recommend its own service once imports are large.
- Is eventual consistency acceptable? Vector search may lag MySQL by a few seconds during a big import. The read path already re-checks MySQL, so this is only a freshness question, not a correctness one.
