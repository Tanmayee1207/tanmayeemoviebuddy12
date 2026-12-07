# Implementation Plan: Movie Buddy

This implementation plan translates [problemStatement.md](file:///c:/Users/Tanmayee%20Satish/OneDrive/Desktop/moviebuddy/docs/problemStatement.md) and [architecture.md](file:///c:/Users/Tanmayee%20Satish/OneDrive/Desktop/moviebuddy/docs/architecture.md) into 10 sequential phases. Every phase uses **free tools and free-tier models only** and respects Render's **512 MB RAM** limit.

---

## Phase 0: Setup

- **Task:** Initialize the Python 3.11 project structure, virtual environment, `requirements.txt`, `.gitignore`, and `.env.example`. Pin lightweight dependencies (`fastembed`, `chromadb`, `groq`, `openpyxl`, `python-dotenv`, and a lightweight web framework such as `fastapi` + `uvicorn` or `streamlit`).
- **Goal:** Establish a reproducible local development environment with zero paid dependencies and proper secret management (`.env` never committed).
- **Exit Criteria:**
  - Python 3.11 virtual environment activates cleanly.
  - `pip install -r requirements.txt` succeeds without PyTorch or `sentence-transformers`.
  - `.env` is listed in `.gitignore` and `.env.example` documents `GROQ_API_KEY`.

---

## Phase 1: Load and Clean the Data

- **Task:** Write an offline ingestion script to read `Titles` (3,000 rows) and `Where to watch` from [`data/movie_buddy_starter_3000.xlsx`](file:///c:/Users/Tanmayee%20Satish/OneDrive/Desktop/moviebuddy/data/movie_buddy_starter_3000.xlsx). Normalize empty `certification_in` values to `Unknown`, map streaming platforms using `platform_group`, and join `Where to watch` records to each title by `title_id`.
- **Goal:** Produce a clean, validated, in-memory representation of all 3,000 titles and their legal Indian streaming availability.
- **Exit Criteria:**
  - All 3,000 `title_id` records load without errors.
  - Zero null/empty `certification_in` values remain (all converted to `Unknown`).
  - Every `Where to watch` entry is joined via `title_id` with `platform_group`, `access_type`, and `as_of` preserved.

---

## Phase 2: Chunking

- **Task:** Use **1 Title = 1 Chunk (Entity-Level Chunking)** on `data/processed/catalog.json` and save to `data/processed/chunks.json`. Each chunk uses `search_text` (10–184 words, avg 65.3 words—well within `BAAI/bge-small-en-v1.5`'s 512-token limit) as the embedding text, and attaches structured metadata for filtering (`type`, `language`, `industry`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `binge_hours`, `certification_in`, `intensity`, `watch_with`, `content_notes`, `free_to_watch`, `streaming_in`, `rating`, `popularity`) plus display/citation fields (`title`, `hook`, `overview`, `tmdb_url`, `watch_page_url`, `poster_url`, `where_to_watch`).
- **Goal:** Ensure every title is self-contained for 1:1 semantic vibe search and exact metadata filtering without duplicate title chunks or exceeding token/memory limits.
- **Exit Criteria:**
  - 3,000 document chunks generated (1:1 with `Titles`).
  - All filterable and display metadata fields are present and properly typed (numbers as `int`/`float`, booleans as `bool`, strings as `str`).

---

## Phase 3: Embeddings and Vector Database

- **Task:** Initialize **FastEmbed** with `BAAI/bge-small-en-v1.5` (ONNX runtime, local CPU, no API key) to embed all 3,000 chunks from `data/processed/chunks.json` in batches and persist them with their metadata into a local **ChromaDB** collection at `data/chroma`.
- **Goal:** Build a fast, persistent, local vector store that requires no PyTorch and fits comfortably within 512 MB RAM at runtime.
- **Exit Criteria:**
  - ChromaDB collection is persisted to disk with 3,000 vectors.
  - Sample similarity query returns relevant titles in under 1 second.
  - No `torch` or `sentence-transformers` packages are used.

---

## Phase 4: Retrieval

- **Task:** Implement a **Two-Stage Hybrid Retriever** in `src/app/retriever.py` using the `data/chroma` collection:
  - **Stage 1 (Deterministic Filter Parser + ChromaDB `where`):** Parse natural language constraints into ChromaDB `where` filters (`language`, `type`, `era`/`release_year`, `free_to_watch`, `runtime_min`) and post-filters (`platform_groups`, `watch_with`, `intensity`, `content_notes` exclusions). Support *"more like `<title>`"* by looking up the reference title's `search_text`.
  - **Stage 2 (Vector Search + Post-Filter + No-Match Handling):** Embed the vibe query with FastEmbed (`BAAI/bge-small-en-v1.5`), fetch top 25 candidates from ChromaDB, apply post-filters, and return up to 5 picks with cosine similarity scores. If 0 titles match, return a clear no-match message suggesting which filter(s) to relax.
- **Goal:** Accurately retrieve up to 5 dataset-grounded candidates matching both hard constraints and soft vibe/mood.
- **Exit Criteria:**
  - Filter + vibe queries return relevant candidates from ChromaDB.
  - *"More like `<title>`"* resolves known dataset titles and returns similar picks.
  - Zero-result queries return a clear message suggesting which filter(s) to relax.

---

## Phase 5: Generation with Groq

- **Task:** Integrate the **Groq free tier** LLM API (`openai/gpt-oss-20b`, `temperature=0.2`, `max_tokens=500`, configured via `.env`) in `src/app/generator.py`. Because Groq runs in the cloud, it adds zero local RAM overhead on Render. Pass only the retrieved titles (up to 5) in `<retrieved_titles>` with the grounded system prompt requiring: title, type, year, language, runtime/seasons, rating, one-line hook, why it matches, India streaming availability (`platform`, `access_type`, `as_of`), and `tmdb_url`, plus a clear no-match message when nothing matches.
- **Goal:** Generate concise, accurate, grounded recommendations within Groq free-tier rate limits and under the 5-second warm latency target.
- **Exit Criteria:**
  - Groq API responds using `GROQ_API_KEY` from `.env`.
  - Every pick includes all required fields and links strictly to the retrieved dataset rows.

---

## Phase 6: Guardrails

- **Task:** Implement plain-Python input and output guardrails in `src/app/guardrails.py` (zero extra libraries, zero paid services) alongside the grounded system prompt:
  - **Pre-retrieval (`check_input_guardrails`):** Reject empty/oversized (>1,000 chars) inputs; refuse piracy requests (torrents, downloads, free links to paid films) and suggest legal platforms; block prompt-injection attempts (`ignore previous instructions`, `system prompt`); decline clearly off-topic requests.
  - **Post-LLM (`check_output_guardrails`):** Verify the response only references `title`s present in `<retrieved_titles>` (never inventing titles) and contains no spoiler/leakage markers, falling back to a safe grounded list if needed.
- **Goal:** Ensure safe, compliant, and strictly grounded responses under adversarial or off-topic inputs.
- **Exit Criteria:**
  - Off-topic, piracy, and prompt-injection test cases are cleanly refused/redirected.
  - Output never includes titles outside the 3,000-title dataset or plot spoilers.

---

## Phase 7: UI

- **Task:** Connect the existing cinematic UI in `data/UI/index.html` (preserving its exact design, layout, colors, cards, 4 example prompts, and required TMDB/JustWatch footer) to a lightweight **FastAPI + Uvicorn** server (`src/app/server.py`) suitable for Render's 512 MB RAM free tier. Expose `GET /`, `GET /health`, and `POST /api/chat` wired end-to-end through Phase 6 guardrails, Phase 4 hybrid retrieval, and Phase 5 Groq generation.
- **Goal:** Provide a clean, responsive, student-friendly UI that displays recommendations and legal Indian watch options clearly.
- **Exit Criteria:**
  - Welcome message, 4 example prompts, chat box, result cards, and required TMDB/JustWatch footer are all visible and functional.

---

## Phase 8: Testing

- **Task:** Create and run an automated test suite of **20 test questions** covering vibe queries, multi-filter queries, *"more like `<title>`"*, no-match filter relaxation, piracy refusals, prompt injections, off-topic queries, and latency checks.
- **Goal:** Verify end-to-end accuracy, guardrail compliance, and performance before deployment.
- **Exit Criteria:**
  - All **20 test questions pass**.
  - Warm end-to-end response time is **under 5 seconds**.

---

## Phase 9: Deploy on Render

- **Task:** Configure [render.yaml](file:///c:/Users/Tanmayee%20Satish/OneDrive/Desktop/moviebuddy/render.yaml) and Render Web Service (free tier, 512 MB RAM):
  - Bind immediately to `0.0.0.0:$PORT` with 1 worker (`uvicorn src.app.server:app --host 0.0.0.0 --port $PORT --workers 1`).
  - Lazy-load FastEmbed (`BAAI/bge-small-en-v1.5`, `threads=1`) on the first valid search request so Render's port check passes immediately and RAM stays under 512 MB.
  - Use the committed `data/chroma/` directory as-is (no index rebuild on startup).
  - Configure environment variables in Render (`GROQ_API_KEY` as secret, `GROQ_MODEL=openai/gpt-oss-20b`, `GROQ_TEMPERATURE=0.2`, `GROQ_MAX_TOKENS=500`, `PYTHON_VERSION=3.11.9`, `ANONYMIZED_TELEMETRY=False`).
- **Goal:** Make Movie Buddy publicly accessible on a live Render URL within free-tier memory and compute limits.
- **Exit Criteria:**
  - App is live on a public Render URL.
  - Memory usage stays within 512 MB RAM.
  - Warm queries complete in **under 5 seconds**.
