"""Phase 7: Lightweight FastAPI server connecting data/UI/index.html to Movie Buddy."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _retriever
    _retriever = MovieRetriever()
    yield


app = FastAPI(title="Movie Buddy API", lifespan=lifespan)


class ChatRequest(BaseModel):
    query: str


@app.get("/")
def serve_ui() -> FileResponse:
    """Serve the exact Movie Buddy single-page UI."""
    return FileResponse(UI_HTML_PATH, media_type="text/html")


@app.get("/health")
def health() -> dict[str, object]:
    """Health check endpoint for Render."""
    count = _retriever.collection.count() if _retriever else 0
    return {"status": "ok", "catalog_count": count}


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict[str, object]:
    """Run guardrails -> retrieval -> Groq generation and return UI card data."""
    global _retriever
    if _retriever is None:
        _retriever = MovieRetriever()
    return answer_for_ui(req.query, retriever=_retriever)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("src.app.server:app", host="0.0.0.0", port=port, reload=False)
