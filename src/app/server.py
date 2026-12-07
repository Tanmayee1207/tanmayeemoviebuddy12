"""Phase 7 & 9: Lightweight FastAPI server optimized for Render 512 MB RAM free tier."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from src.app.generator import answer_for_ui
from src.app.retriever import MovieRetriever

load_dotenv()

UI_HTML_PATH = Path("data/UI/index.html")
_retriever: MovieRetriever | None = None
_retriever_lock = threading.Lock()


def get_retriever() -> MovieRetriever:
    """Lazy-load FastEmbed + committed ChromaDB on the first valid search request."""
    global _retriever
    if _retriever is None:
        with _retriever_lock:
            if _retriever is None:
                _retriever = MovieRetriever()
    return _retriever


app = FastAPI(title="Movie Buddy API")


class ChatRequest(BaseModel):
    query: str


@app.get("/")
def serve_ui() -> FileResponse:
    """Serve the exact Movie Buddy single-page UI."""
    return FileResponse(UI_HTML_PATH, media_type="text/html")


@app.get("/health")
def health() -> dict[str, object]:
    """Immediate health check for Render (does not force-load the embedding model)."""
    if _retriever is None:
        return {"status": "ok", "model_loaded": False, "catalog_count": None}
    return {
        "status": "ok",
        "model_loaded": True,
        "catalog_count": _retriever.collection.count(),
    }


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict[str, object]:
    """Run guardrails -> lazy retrieval -> Groq generation and return UI card data."""
    return answer_for_ui(req.query, retriever_factory=get_retriever)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("src.app.server:app", host="0.0.0.0", port=port, reload=False, workers=1)
