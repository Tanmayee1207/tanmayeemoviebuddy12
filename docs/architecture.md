# System Architecture: Movie Buddy

This document describes the architecture of **Movie Buddy**, derived from [problemStatement.md](file:///c:/Users/Tanmayee%20Satish/OneDrive/Desktop/moviebuddy/docs/problemStatement.md). The system is split into two distinct pipelines:

1. **Offline Ingestion:** Runs once (or when the Excel dataset is updated) to clean, chunk, embed, and persist the 3,000-title catalog into a local ChromaDB vector store.
2. **Online Retrieval & Generation:** Runs on Render (512 MB RAM free tier) to handle user queries in under 5 seconds once warm, enforcing strict dataset grounding and guardrails.

---

## High-Level System Overview

```mermaid
flowchart LR
    subgraph Offline["Offline Ingestion"]
        XLSX["data/movie_buddy_starter_3000.xlsx<br/>(Titles + Where to watch)"]
        Clean["Load & Clean<br/>(Empty cert = Unknown)"]
        Embed["FastEmbed<br/>(BAAI/bge-small-en-v1.5 ONNX)"]
        DB[("ChromaDB<br/>(Local Persistent Store)")]
        XLSX --> Clean --> Embed --> DB
    end

    subgraph Online["Online Retrieval & Generation"]
        UI["Chat UI<br/>(Welcome + 4 Prompts + Cards)"]
        GuardIn["Input Guardrails<br/>(Scope, Piracy, Injection)"]
        Parse["Query & Filter Parser<br/>(Language, Platform, Vibe)"]
        Search["Hybrid Retrieval<br/>(Metadata Filter + Vector Search)"]
        LLM["Groq Free Tier LLM<br/>(Grounded Generation)"]
        GuardOut["Output Guardrails<br/>(No Spoilers, Dataset Only)"]
        UI --> GuardIn --> Parse --> Search --> LLM --> GuardOut --> UI
    end

    DB -.->|"Read-only queries"| Search
```

---

## 1. Offline Ingestion Pipeline

The offline pipeline processes [`data/movie_buddy_starter_3000.xlsx`](file:///c:/Users/Tanmayee%20Satish/OneDrive/Desktop/moviebuddy/data/movie_buddy_starter_3000.xlsx) into a persistent vector database so that the online web service never needs to load Excel files or compute document embeddings at runtime.

```mermaid
flowchart TD
    A["Read Excel Workbook<br/>(Titles & Where to watch sheets)"] --> B["Clean & Normalize<br/>(Empty certification_in -> Unknown)"]
    B --> C["Join Streaming Data<br/>(Group by title_id using platform_group)"]
    C --> D["Prepare Chunks & Metadata<br/>(search_text + filterable fields)"]
    D --> E["Generate Embeddings<br/>(FastEmbed BAAI/bge-small-en-v1.5 ONNX)"]
    E --> F[("Persist to ChromaDB<br/>(Local directory committed/mounted)")]
```

### Key Offline Steps
- **Load & Clean:**
  - Read `Titles` (3,000 rows) and `Where to watch` sheets.
  - Treat empty `certification_in` as `Unknown` (never assume safe or unsafe).
  - Use `platform_group` for clean platform filtering (e.g., `Netflix`, `Amazon Prime Video`, `JioHotstar`).
- **Chunking & Metadata:**
  - Each title is represented as a single document using `search_text` as the embedding input.
  - Attach structured metadata for pre-filtering: `title_id`, `type`, `language`, `industry`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `binge_hours`, `certification_in`, `intensity`, `watch_with`, `content_notes`, `free_to_watch`, `streaming_in`, `rating`, `popularity`.
  - Store display & citation fields (`hook`, `overview`, `tmdb_url`, `watch_page_url`, `poster_url`, `as_of`) in metadata or a lightweight lookup.
- **Embeddings & Storage:**
  - Use **FastEmbed** with `BAAI/bge-small-en-v1.5` (ONNX runtime—no PyTorch or `sentence-transformers` to stay within Render's 512 MB RAM limit).
  - Persist vectors and metadata to **ChromaDB** locally.

---

## 2. Online Retrieval & Generation Pipeline

The online pipeline handles live user requests within the 512 MB RAM Render web service, aiming for **< 5 seconds** response time once warm.

```mermaid
flowchart TD
    U["User Natural Language Query"] --> G1{"Input Guardrails<br/>(Movies/Series? Piracy? Injection?)"}
    G1 -->|"Blocked / Off-topic"| R1["Refusal / Redirect<br/>(Suggest legal platforms for piracy)"]
    G1 -->|"Valid"| P["Extract Filters & Vibe<br/>(Language, Era, Length, Platform, Mood)"]
    P --> E["Embed Vibe Query<br/>(FastEmbed BAAI/bge-small-en-v1.5)"]
    E --> C[("ChromaDB Query<br/>(Metadata Where-Filter + Top-K Vector Search)")]
    C --> M{"Matches Found?"}
    M -->|"No"| R2["No-Match Response<br/>(Suggest which filter to relax)"]
    M -->|"Yes (up to 5)"| L["Groq Free Tier LLM<br/>(Format picks, why it matches, legal India availability)"]
    L --> G2["Output Guardrails<br/>(Verify dataset-only, no spoilers, TMDB link)"]
    G2 --> UI["Render Result Cards + Footer"]
```

### Key Online Components
- **Input Guardrails:**
  - Decline non-movie/series queries.
  - Refuse piracy requests (torrents, downloads, free links to paid films) and suggest legal platforms instead.
  - Ignore prompt-injection attempts trying to override system rules.
- **Query & Filter Parsing:**
  - Extract structured filters: `language`, `type` (movie/series), `era`/`release_year`, `length_bucket`/`runtime_min`, `platform_group`, `free_to_watch`, `certification_in`, `intensity`, `content_notes` to avoid, and `watch_with`.
  - Handle *"more like `<title>`"* queries by looking up the reference title's `search_text` / embedding.
- **Hybrid Retrieval (ChromaDB):**
  - Apply ChromaDB metadata `where` filters for hard constraints.
  - Perform vector similarity search on the vibe/mood/plot query.
  - If 0 results match, return a helpful message suggesting which filter(s) to relax.
- **Grounded Generation (Groq Free Tier):**
  - Pass only the retrieved candidate titles (up to 5) to the Groq LLM.
  - Enforce **no spoilers** (describe titles only using `hook` and `overview`).
  - Include for every pick: title, type, year, language, runtime/seasons, rating, one-line hook, why it matches, where to watch in India (`platform`, `access_type`, `as_of` date), and `tmdb_url`.
- **UI & Attribution:**
  - Welcome message, 4 example prompts, chat box, and result cards.
  - Required footer: `This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability by JustWatch.`
