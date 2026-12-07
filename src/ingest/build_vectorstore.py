"""Phase 3: Embed all chunks with FastEmbed (BAAI/bge-small-en-v1.5 ONNX) and persist to ChromaDB."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import chromadb
from fastembed import TextEmbedding

CHUNKS_PATH = Path("data/processed/chunks.json")
CHROMA_DIR = Path("data/chroma")
COLLECTION_NAME = "movie_buddy"
MODEL_NAME = "BAAI/bge-small-en-v1.5"


def build_vectorstore(
    chunks_path: Path = CHUNKS_PATH,
    chroma_dir: Path = CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
    batch_size: int = 128,
) -> chromadb.Collection:
    """Embed all chunks and persist them in a local ChromaDB collection."""
    chunks: list[dict[str, Any]] = json.loads(chunks_path.read_text(encoding="utf-8"))

    embedder = TextEmbedding(model_name=MODEL_NAME)
    chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(chroma_dir))

    # Recreate collection cleanly on full rebuild
    try:
        client.delete_collection(name=collection_name)
    except Exception:
        pass

    collection = client.create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )

    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        ids = [c["id"] for c in batch]
        docs = [c["text"] for c in batch]
        metas = [c["metadata"] for c in batch]
        embeddings = [vec.tolist() for vec in embedder.embed(docs)]

        collection.add(
            ids=ids,
            documents=docs,
            metadatas=metas,
            embeddings=embeddings,
        )

    return collection


def search_sample(query: str = "family thriller", n_results: int = 5) -> None:
    """Run a sample semantic search against the persisted ChromaDB collection."""
    embedder = TextEmbedding(model_name=MODEL_NAME)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(name=COLLECTION_NAME)

    query_vec = next(embedder.embed([query])).tolist()
    results = collection.query(
        query_embeddings=[query_vec],
        n_results=n_results,
        include=["metadatas", "distances"],
    )

    print(f"\nSample search for '{query}' (top {n_results}):")
    for idx, (meta, dist) in enumerate(
        zip(results["metadatas"][0], results["distances"][0]), start=1
    ):
        print(
            f"  {idx}. [{meta.get('title_id')}] {meta.get('title')} ({meta.get('release_year')}, "
            f"{meta.get('type')}, {meta.get('language')}) | rating={meta.get('rating')} | "
            f"watch_with={meta.get('watch_with')} | streaming={meta.get('platform_groups')} | "
            f"distance={dist:.4f}"
        )


if __name__ == "__main__":
    col = build_vectorstore()
    print(f"Persisted {col.count()} chunks to {CHROMA_DIR} (collection='{COLLECTION_NAME}').")
    search_sample("family thriller", n_results=5)
