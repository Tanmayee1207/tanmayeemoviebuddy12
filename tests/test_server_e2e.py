"""End-to-end integration tests for Phase 7 & 9 FastAPI server, lazy loading, and UI."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

import src.app.server as server_mod


def test_ui_and_chat_e2e() -> None:
    # Reset global retriever to verify lazy loading behavior
    server_mod._retriever = None

    with TestClient(server_mod.app) as client:
        # 1. Server binds & /health responds immediately without loading the model
        health_before = client.get("/health")
        assert health_before.status_code == 200
        assert health_before.json()["status"] == "ok"
        assert health_before.json()["model_loaded"] is False

        home = client.get("/")
        assert home.status_code == 200
        assert "Movie Buddy" in home.text
        assert "This product uses the TMDB API" in home.text
        assert "/api/chat" in home.text

        # 2. Guardrail request does not need to load the embedding model
        res_piracy = client.post(
            "/api/chat",
            json={"query": "Where can I download Pushpa 2 torrent for free?"},
        )
        assert res_piracy.status_code == 200
        data_piracy = res_piracy.json()
        assert data_piracy["allowed"] is False
        assert data_piracy["guardrail_reason"] == "piracy"
        assert data_piracy["cards"] == []

        # 3. First valid search triggers lazy load of FastEmbed + committed ChromaDB
        res_ok = client.post(
            "/api/chat",
            json={"query": "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"},
        )
        assert res_ok.status_code == 200
        data_ok = res_ok.json()
        assert data_ok["allowed"] is True
        assert 1 <= len(data_ok["cards"]) <= 5
        top_card = data_ok["cards"][0]
        assert top_card["title"]
        assert top_card["tmdb_url"].startswith("https://")
        assert isinstance(top_card["where_to_watch"], list)

        # Health now reflects loaded model and 3,000 committed titles
        health_after = client.get("/health")
        assert health_after.status_code == 200
        assert health_after.json()["model_loaded"] is True
        assert health_after.json()["catalog_count"] == 3000

        # 4. Subsequent warm query completes well under 5 seconds
        t0 = time.perf_counter()
        res_empty = client.post(
            "/api/chat",
            json={"query": "Kannada sci-fi series under 10 minutes on Apple TV+"},
        )
        dt_warm = time.perf_counter() - t0
        assert res_empty.status_code == 200
        data_empty = res_empty.json()
        assert data_empty["allowed"] is True
        assert data_empty["cards"] == []
        assert data_empty["relaxation_message"]
        assert len(data_empty["relax_actions"]) >= 1
        assert dt_warm < 5.0
