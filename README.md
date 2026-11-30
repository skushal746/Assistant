# Listing Assistant

A generic, configurable chat assistant for any business that publishes listings: car dealerships, apartment communities, or any other type you add. Manage organizations and their listings in a web UI. Every change is saved to **MySQL** (source of truth) and indexed in a **vector database** (ChromaDB). A chatbot answers customer questions with retrieval-augmented generation, in **text mode** or **speech mode**.

## Architecture

```
Browser UI (app/static)
  ├─ Listings / Organizations admin ──► FastAPI ──► ListingService   ──► MySQL   (source of truth)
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

**Write flow.** `ListingService` commits the change to MySQL, then upserts (or deletes) the matching vector. If the vector write fails, the MySQL change stays and the row is marked `vector_sync_status = failed`. `POST /api/sync/resync` repairs these.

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
# 4. Seed sample data: 10 car dealerships (60 vehicles) and 3 apartment communities (15 units)
#    (writes MySQL and the vector index). Use --dataset vehicles|apartments to pick one.
export $(grep -v '^#' .env | xargs)   # or set the variables another way
python -m scripts.seed                # add --force to wipe and reseed

# 5. Run
uvicorn app.main:app --reload
```

Open http://localhost:8000.

- **Listings**: filter by organization, type, status or search text. Add, edit or delete listings. The form fields come from the listing type, so a vehicle shows make/model/VIN and an apartment shows bedrooms/lease term. Each row shows its vector sync status.
- **Organizations**: add, edit or delete organizations (deleting one removes its listings and their vectors).
- **Sync**: counts per sync status, and a resync button.
- **Assistant**: one chatbot with two modes.
  - **Text**: type a question.
  - **Speech**: press and hold the button, speak, release. The transcript is shown, the answer is shown and read aloud. Speech mode needs microphone permission, which browsers grant on `localhost`.
  - Both modes accept an organization filter, a listing-type filter and a max-price filter.
  - The assistant's name and persona come from `ASSISTANT_NAME` and `ASSISTANT_DOMAIN` in `.env`.

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/config` | assistant name for the UI |
| GET | `/api/listing-types` | listing types and their attribute fields |
| GET/POST | `/api/organizations` | |
| PUT/DELETE | `/api/organizations/{id}` | delete cascades to listings and vectors |
| GET/POST | `/api/listings` | query: `organization_id`, `listing_type`, `status`, `q` |
| PUT/DELETE | `/api/listings/{id}` | attributes are validated against the listing type |
| GET | `/api/sync/status` | |
| POST | `/api/sync/resync` | re-indexes every listing from MySQL |
| POST | `/api/chat` | text mode: `{question, organization_id?, listing_type?, max_price?}` |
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
| `frontend` | Independent UI app | A separate project in `frontend/` with its own `package.json` and build. It talks to `backend` only through the HTTP API. In dev, a Vite dev server with hot reload. In production, an nginx container that serves the built files and proxies `/api` to `backend`, so the browser stays on one origin and no CORS setup is needed. |

**Why this first:** each part then has its own lifecycle. The database and vector store keep their data in volumes, the backend can be rebuilt or scaled without touching data, and the UI can change without restarting the API.

**What changes:**
- Add a `Dockerfile` for the backend, and one for the frontend (a multi-stage build: Node builds the app, nginx serves it).
- Create `frontend/` with the Vite project, and move `app/static/` into it.
- Generate the frontend's API client from the backend's OpenAPI schema, and commit the generated output so the build doesn't need a running backend.
- Add `chroma` to `docker-compose.yml` and switch `app/vector_store.py` from `chromadb.PersistentClient` to `chromadb.HttpClient`.
- Use container hostnames (`mysql`, `chroma`) for the backend's connection settings. Keep `127.0.0.1` for local runs outside Docker, through separate env values.
- Make the backend wait for the MySQL and Chroma healthchecks before starting.
- Run the seed as a one-off job (`docker compose run --rm backend python -m scripts.seed`) rather than on every start.
- Pass `ANTHROPIC_API_KEY` from `.env` through compose, and keep it out of the image.

**Decoupling the UI so it can grow:**
- The UI is a separate app in `frontend/`. The backend never serves UI files, so the `StaticFiles` mount in `app/main.py` is removed once the frontend container is working.
- The API is the only contract between them. FastAPI publishes its OpenAPI schema, and the frontend generates its typed client from that schema. A backend change that breaks the UI fails at build time, not in production.
- Organise the frontend by feature (for example `frontend/src/features/chat`, `features/admin`, `features/import`), each with its own routes, components and API calls. Adding a feature means adding a folder and registering a route, without editing shared code. Shared pieces (API client, layout, design tokens) live in `frontend/src/shared/`.
- Per-site chatbots (improvement 4) become a route parameter on the same app, not a separate build.
- Add a frontend test runner and lint step to the same compose setup, so each feature can be checked on its own.

**Open decisions:**
- Framework: this plan assumes React with Vite and TypeScript. The current vanilla JS in `app/static/` would be ported. Confirm before the port starts.
- Default `docker compose up` to a dev setup with hot reload, or a production-style build? Proposed: dev by default, with a `docker-compose.prod.yml` for the production build.
- Browser microphone access needs `localhost` or HTTPS, so speech mode won't work when the UI is reached over a plain LAN IP.

### 2. Import listings from any website

Today the only way to get data in is the admin UI or the seed script. The second improvement is an import pipeline that loads listings from a website, whether it is a car dealership or an apartment leasing site, into MySQL and the vector index in one step.

**Generalize the data model first.** *Done: the app now uses a generic `listings` table with type-specific attributes (see `app/listing_types.py`).* The original options were:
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

### 4. A chat scoped to a particular website

Today the assistant searches the whole inventory, across all dealerships. The fourth improvement gives each website its own chatbot that answers only from that site's data, with its own name, tone and greeting. A car dealership's site would get a chat about its own cars; an apartment community's site would get a chat about its own units.

**Make the website a first-class entity.** Add a `sites` table (`id`, `name`, `domain`, `site_type` = `dealership` | `apartment`, `public_key`, `assistant_name`, `greeting`, `system_prompt_extra`, `allowed_origins`). A dealership or property is linked to one site, and every listing belongs to a site through that link.

**Scope every layer to the site:**
- **MySQL:** listings and chat sessions carry a `site_id`. Queries filter on it, and each API key or public key resolves to exactly one site.
- **Vector database:** each vector's metadata includes `site_id`, and every search filters on it. Retrieval can't return another site's listings even if the question names them.
- **Prompt:** the site's `assistant_name`, tone and `system_prompt_extra` are added to the system prompt, and the context is limited to that site's verified listings.
- **Sessions:** conversation history is stored per site and per visitor, so one site's chat history doesn't leak into another's.

**Two ways to isolate the vectors:**
- **One collection, `site_id` filter (recommended to start).** Simple to run and back up, and a single index per model version. The filter must be applied on every query, which the search function can enforce.
- **One collection per site.** Stronger isolation and easy per-site deletion, but more collections to manage and re-index when the embedding model changes.

**Delivery to a website:**
- A **chat page** per site at a URL like `/chat/{site_key}` for testing and standalone use.
- An **embeddable widget**: a `<script>` snippet the site owner pastes into their pages, which loads the chat in a frame. Restrict it with `allowed_origins` so the key can't be used from other domains.
- A **public key** that only identifies the site. It must not grant admin access, so the admin API keeps its own credentials.

**Admin side:**
- A **Sites** tab to create a site, set its assistant name, greeting and extra instructions, and copy its embed snippet.
- Imports and manual edits choose a site, so each listing has an owner.
- Per-site stats: number of listings, sync status, and recent questions to see what visitors ask.

**Constraints to plan for:**
- **Isolation is enforced in code, not by the model.** The prompt can ask the assistant to stay on topic, but only the query filter keeps data separate. Tests should check that a question about another site's listing returns nothing.
- **Abuse.** Public chat endpoints cost money per request, so add rate limits per visitor and per site, and a cap on conversation length.
- **Speech mode on embedded pages** needs the widget to be served over HTTPS on the site's domain, because browsers require a secure context for microphone access.

**Open decisions:**
- Should the first version support both dealerships and apartments, or only dealerships?
- Do visitors need accounts, or is an anonymous session per browser enough?
- Should sites share one vector collection with a filter, or get their own collections?
- Who owns a site's admin login? One login for the whole app, or one per site?

### 5. Voice or text chat, for each site

The app already has a text/speech toggle in its Assistant tab, but it's a single internal chat. This improvement brings the same choice to every site's chatbot from improvement 4, and makes the voice path work well for visitors on their own websites.

**Behavior:**
- Each site chat shows a **Text / Voice** switch. Visitors can switch at any time, and the conversation carries over.
- **Voice** is press-and-hold to talk, or optional hands-free mode with voice activity detection that sends when the visitor pauses.
- Answers are shown as text and, in voice mode, read aloud. Visitors can stop playback or type a follow-up while audio is playing.
- A site can disable either mode, for example a text-only chat on a site where visitors are usually on mobile and prefer typing.

**Making voice feel responsive:**
- **Streaming.** Stream the LLM answer token by token into the text view, and start TTS on the first complete sentence rather than waiting for the full reply. This is the biggest factor in how fast voice feels.
- **Interruption.** If the visitor starts speaking while the assistant is talking, stop playback and take the new question.
- **Speech output format.** Ask the model for short, spoken-friendly answers in voice mode (no markdown, no long lists), and strip markup before TTS.
- **Language.** Detect or let the site set the language for both STT and TTS. Whisper handles many languages; gTTS needs a language code per reply.

**Delivery and browser constraints:**
- The embedded widget needs HTTPS on the site's domain, because microphone access requires a secure context.
- Autoplay of audio is blocked until the visitor has interacted with the page, so the first reply after page load may need a tap to play.
- Mobile browsers handle recording differently; test the widget on iOS Safari and Android Chrome, not only on desktop.

**Quality and safety:**
- **Transcript review.** Store the transcript with each voice turn so staff can check misheard words, which are the most common cause of wrong answers in voice mode.
- **Confirmation for key facts.** When a voice answer names a price or a unit, repeat the dealership or property name so a misheard word is less likely to mislead the visitor.
- **Usage limits.** Voice costs more than text (speech-to-text, TTS, and longer audio), so apply rate limits and a maximum recording length per visitor.

**What changes in the code:**
- The per-site chat page and widget get the same mode switch as the admin Assistant tab.
- The voice endpoints (`/api/voice/chat`, `/api/tts`) gain a `site_id` and language parameter, and move to streaming responses.
- Speech-to-text and text-to-speech run in the backend, so the widget stays a thin client.

**Open decisions:**
- Should the first version stream responses, or start with request/response and add streaming later?
- Hands-free voice (voice activity detection) or press-and-hold only?
- Which languages must be supported at launch?
- Should the speech services move to a hosted provider for better quality and latency, or stay local (faster-whisper, gTTS)? Local keeps data on your infrastructure but gTTS needs internet and voices are basic.
