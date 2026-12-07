"""Phase 4: Two-stage hybrid retriever (deterministic filters + ChromaDB cosine search)."""

from __future__ import annotations

import gc
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings
from fastembed import TextEmbedding

CHROMA_DIR = Path("data/chroma")
COLLECTION_NAME = "movie_buddy"
MODEL_NAME = "BAAI/bge-small-en-v1.5"

LANGUAGES = [
    "Kannada",
    "Hindi",
    "Tamil",
    "Telugu",
    "Malayalam",
    "English",
    "Korean",
    "Japanese",
    "Spanish",
    "French",
]

PLATFORMS = [
    "Netflix",
    "Amazon Prime Video",
    "Prime Video",
    "JioHotstar",
    "Hotstar",
    "ZEE5",
    "SonyLIV",
    "aha",
    "Sun NXT",
    "YouTube",
    "Apple TV",
]

PLATFORM_ALIASES = {
    "hotstar": "JioHotstar",
    "jiohotstar": "JioHotstar",
    "prime video": "Amazon Prime Video",
    "amazon prime video": "Amazon Prime Video",
    "netflix": "Netflix",
    "zee5": "ZEE5",
    "sonyliv": "SonyLIV",
    "aha": "aha",
    "sun nxt": "Sun NXT",
    "youtube": "YouTube",
    "apple tv": "Apple TV",
}


@dataclass
class ParsedFilters:
    languages: list[str] = field(default_factory=list)
    content_type: str | None = None
    free_to_watch: bool | None = None
    max_runtime_min: int | None = None
    platforms: list[str] = field(default_factory=list)
    watch_with: str | None = None
    intensity: str | None = None
    exclude_notes: list[str] = field(default_factory=list)
    more_like_title: str | None = None


def parse_query_filters(query: str) -> ParsedFilters:
    """Extract structured facts, free_to_watch, runtime, and platform filters."""
    q_lower = query.lower()
    pf = ParsedFilters()

    for lang in LANGUAGES:
        if re.search(rf"\b{re.escape(lang.lower())}\b", q_lower):
            pf.languages.append(lang)

    if re.search(r"\b(series|show|shows|web series|tv)\b", q_lower):
        pf.content_type = "Series"
    elif re.search(r"\b(movie|movies|film|films)\b", q_lower):
        pf.content_type = "Movie"

    if re.search(r"\b(free|free to watch|no subscription)\b", q_lower):
        pf.free_to_watch = True

    # Runtime parsing: "under 2 hours", "under 90 min", "less than 2 hrs"
    hr_match = re.search(r"(?:under|less than|below|<)\s*(\d+(?:\.\d+)?)\s*(?:hr|hrs|hour|hours)", q_lower)
    min_match = re.search(r"(?:under|less than|below|<)\s*(\d+)\s*(?:min|mins|minutes)", q_lower)
    if hr_match:
        pf.max_runtime_min = int(float(hr_match.group(1)) * 60)
    elif min_match:
        pf.max_runtime_min = int(min_match.group(1))

    for alias, canonical in PLATFORM_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", q_lower) and canonical not in pf.platforms:
            pf.platforms.append(canonical)

    for ctx in ("Family", "Friends", "Alone", "Date"):
        if re.search(rf"\b{ctx.lower()}\b", q_lower):
            pf.watch_with = ctx
            break

    if re.search(r"\b(light|feel-good|feel good|chill)\b", q_lower):
        pf.intensity = "Light"
    elif re.search(r"\b(heavy|intense|dark)\b", q_lower):
        pf.intensity = "Heavy"

    if re.search(r"\bno gore\b", q_lower):
        pf.exclude_notes.append("Gore")
    if re.search(r"\bno violence\b", q_lower):
        pf.exclude_notes.append("Violence")

    like_match = re.search(r"more like\s+(.+)", q_lower)
    if like_match:
        pf.more_like_title = like_match.group(1).strip(" .?!\"'")

    return pf


def _build_where_clause(pf: ParsedFilters) -> dict[str, Any] | None:
    conditions: list[dict[str, Any]] = []
    if len(pf.languages) == 1:
        conditions.append({"language": pf.languages[0]})
    elif len(pf.languages) > 1:
        conditions.append({"language": {"$in": pf.languages}})

    if pf.content_type:
        conditions.append({"type": pf.content_type})
    if pf.free_to_watch is True:
        conditions.append({"free_to_watch": True})
    if pf.max_runtime_min is not None:
        conditions.append({"runtime_min": {"$lte": pf.max_runtime_min}})

    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}


class MovieRetriever:
    """Hybrid retriever over the persisted ChromaDB collection."""

    def __init__(self, chroma_dir: Path = CHROMA_DIR, collection_name: str = COLLECTION_NAME) -> None:
        # Limit ONNX threads and disable Chroma telemetry to fit Render's 512 MB RAM tier
        self.embedder = TextEmbedding(model_name=MODEL_NAME, threads=1)
        self.client = chromadb.PersistentClient(
            path=str(chroma_dir),
            settings=Settings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_collection(name=collection_name)
        gc.collect()

    def retrieve(self, query: str, top_k: int = 5) -> dict[str, Any]:
        pf = parse_query_filters(query)
        search_query = query
        exclude_title: str | None = None

        if pf.more_like_title:
            ref = self.collection.query(
                query_embeddings=[next(self.embedder.embed([pf.more_like_title])).tolist()],
                n_results=1,
                include=["documents", "metadatas"],
            )
            if ref["documents"] and ref["documents"][0]:
                search_query = ref["documents"][0][0]
                exclude_title = ref["metadatas"][0][0].get("title")

        where_clause = _build_where_clause(pf)
        query_vec = next(self.embedder.embed([search_query])).tolist()

        raw = self.collection.query(
            query_embeddings=[query_vec],
            where=where_clause,
            n_results=25,
            include=["metadatas", "distances"],
        )

        candidates = []
        for meta, dist in zip(raw["metadatas"][0], raw["distances"][0]):
            if exclude_title and meta.get("title") == exclude_title:
                continue
            if pf.platforms:
                pg = meta.get("platform_groups", "")
                if not any(p in pg for p in pf.platforms):
                    continue
            if pf.watch_with and pf.watch_with not in meta.get("watch_with", ""):
                continue
            if pf.intensity and meta.get("intensity") != pf.intensity:
                continue
            if pf.exclude_notes:
                notes = meta.get("content_notes", "")
                if any(ex in notes for ex in pf.exclude_notes):
                    continue

            where_to_watch = []
            raw_wtw = meta.get("where_to_watch_json")
            if raw_wtw:
                try:
                    where_to_watch = json.loads(raw_wtw)
                except (json.JSONDecodeError, TypeError):
                    where_to_watch = []

            candidates.append(
                {
                    "title_id": meta.get("title_id"),
                    "title": meta.get("title"),
                    "release_year": meta.get("release_year"),
                    "type": meta.get("type"),
                    "language": meta.get("language"),
                    "runtime_min": meta.get("runtime_min"),
                    "seasons": meta.get("seasons", 0),
                    "certification_in": meta.get("certification_in") or "Unknown",
                    "free_to_watch": meta.get("free_to_watch"),
                    "platform_groups": meta.get("platform_groups"),
                    "rating": meta.get("rating"),
                    "hook": meta.get("hook") or "",
                    "overview": meta.get("overview") or "",
                    "poster_url": meta.get("poster_url") or "",
                    "tmdb_url": meta.get("tmdb_url") or "https://www.themoviedb.org",
                    "watch_page_url": meta.get("watch_page_url") or "",
                    "where_to_watch": where_to_watch,
                    "score": round(1.0 - float(dist), 4),
                }
            )
            if len(candidates) >= top_k:
                break

        if not candidates:
            relax_hints = []
            relax_actions = []
            if pf.free_to_watch:
                relax_hints.append("remove 'free to watch'")
                relaxed = re.sub(r"\b(free to watch|free|no subscription)\b", "", query, flags=re.IGNORECASE).strip(" ,")
                relax_actions.append({"label": "Include Subscription", "query": relaxed or query})
            if pf.max_runtime_min:
                relax_hints.append(f"increase runtime above {pf.max_runtime_min} min")
                relaxed = re.sub(
                    r"(?:under|less than|below|<)\s*\d+(?:\.\d+)?\s*(?:hr|hrs|hour|hours|min|mins|minutes)",
                    "",
                    query,
                    flags=re.IGNORECASE,
                ).strip(" ,")
                relax_actions.append({"label": f"Allow > {pf.max_runtime_min} min", "query": relaxed or query})
            if pf.platforms:
                relax_hints.append("broaden streaming platform")
                relaxed = re.sub(r"\bon\s+[^,.]+", "", query, flags=re.IGNORECASE).strip(" ,")
                relax_actions.append({"label": "Any Platform", "query": relaxed or query})
            if pf.languages:
                relax_hints.append("include more languages")
                relax_actions.append({"label": "Any Language", "query": " ".join(w for w in query.split() if w.capitalize() not in LANGUAGES)})
            return {
                "query": query,
                "matches": [],
                "relax_actions": relax_actions,
                "message": "No titles in the dataset matched all criteria. Try to: "
                + (", ".join(relax_hints) if relax_hints else "broaden your filters."),
            }

        return {"query": query, "matches": candidates, "relax_actions": [], "message": None}


if __name__ == "__main__":
    retriever = MovieRetriever()
    test_questions = [
        "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch",
        "Family thriller on JioHotstar or Netflix",
        "More like Iron Man",
    ]
    for q in test_questions:
        res = retriever.retrieve(q, top_k=5)
        print(f"\nQ: {q}")
        if res["message"]:
            print(f"  -> {res['message']}")
        for idx, m in enumerate(res["matches"], start=1):
            print(
                f"  {idx}. [{m['title_id']}] {m['title']} ({m['release_year']}, {m['type']}, "
                f"{m['language']}, {m['runtime_min']}m, free={m['free_to_watch']}) | "
                f"platforms={m['platform_groups']} | score={m['score']}"
            )
