"""Phase 2: Entity-level chunking (1 Title = 1 Chunk) from data/processed/catalog.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CATALOG_PATH = Path("data/processed/catalog.json")
CHUNKS_PATH = Path("data/processed/chunks.json")


def _to_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def _to_str(val: Any, default: str = "") -> str:
    if val is None:
        return default
    return str(val).strip()


def build_chunks(
    catalog_path: Path = CATALOG_PATH,
    chunks_path: Path = CHUNKS_PATH,
) -> list[dict[str, Any]]:
    """Convert each catalog entry into a 1:1 chunk with embedding text and typed metadata."""
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    chunks: list[dict[str, Any]] = []

    for item in catalog:
        tid = _to_str(item.get("title_id"))
        text = _to_str(item.get("search_text"))
        if not tid or not text:
            continue

        watch_list = item.get("where_to_watch", [])
        platform_groups = sorted({w["platform_group"] for w in watch_list if w.get("platform_group")})

        metadata = {
            "title_id": tid,
            "type": _to_str(item.get("type")),
            "title": _to_str(item.get("title")),
            "original_title": _to_str(item.get("original_title")),
            "language": _to_str(item.get("language")),
            "industry": _to_str(item.get("industry")),
            "release_year": _to_int(item.get("release_year")),
            "era": _to_str(item.get("era")),
            "runtime_min": _to_int(item.get("runtime_min")),
            "length_bucket": _to_str(item.get("length_bucket")),
            "seasons": _to_int(item.get("seasons")),
            "binge_hours": _to_float(item.get("binge_hours")),
            "certification_in": _to_str(item.get("certification_in"), "Unknown"),
            "intensity": _to_str(item.get("intensity")),
            "watch_with": _to_str(item.get("watch_with")),
            "content_notes": _to_str(item.get("content_notes")),
            "free_to_watch": bool(item.get("free_to_watch", False)),
            "streaming_in": _to_str(item.get("streaming_in")),
            "platform_groups": ", ".join(platform_groups),
            "rating": _to_float(item.get("rating")),
            "popularity": _to_float(item.get("popularity")),
            "hook": _to_str(item.get("hook")),
            "overview": _to_str(item.get("overview")),
            "tmdb_url": _to_str(item.get("tmdb_url")),
            "watch_page_url": _to_str(item.get("watch_page_url")),
            "poster_url": _to_str(item.get("poster_url")),
            "where_to_watch_json": json.dumps(watch_list, ensure_ascii=False),
        }

        chunks.append(
            {
                "id": tid,
                "text": text,
                "metadata": metadata,
            }
        )

    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    chunks_path.write_text(json.dumps(chunks, indent=2, ensure_ascii=False), encoding="utf-8")
    return chunks


if __name__ == "__main__":
    result = build_chunks()
    print(f"Total chunks created: {len(result)}")
    print("\n--- Sample Chunk 1 ---")
    print(json.dumps(result[0], indent=2, ensure_ascii=False))
    print("\n--- Sample Chunk 2 ---")
    print(json.dumps(result[1], indent=2, ensure_ascii=False))
