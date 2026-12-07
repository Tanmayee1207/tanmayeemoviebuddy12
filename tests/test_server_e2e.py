"""End-to-end integration tests for Phase 7 FastAPI server and UI."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from src.app.server import app


def test_ui_and_chat_e2e() -> None:
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["catalog_count"] == 3000

        home = client.get("/")
        assert home.status_code == 200
        assert "Movie Buddy" in home.text
        assert "This product uses the TMDB API" in home.text
        assert "/api/chat" in home.text

        # 1. Valid vibe + filter query
        t0 = time.perf_counter()
        res_ok = client.post(
            "/api/chat",
            json={"query": "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"},
        )
        dt_ok = time.perf_counter() - t0
        assert res_ok.status_code == 200
        data_ok = res_ok.json()
        assert data_ok["allowed"] is True
        assert 1 <= len(data_ok["cards"]) <= 5
        top_card = data_ok["cards"][0]
        assert top_card["title"]
        assert top_card["tmdb_url"].startswith("https://")
        assert isinstance(top_card["where_to_watch"], list)
        assert dt_ok < 5.0

        # 2. No-match query with relaxation hints
        res_empty = client.post(
            "/api/chat",
            json={"query": "Kannada sci-fi series under 10 minutes on Apple TV+"},
        )
        assert res_empty.status_code == 200
        data_empty = res_empty.json()
        assert data_empty["allowed"] is True
        assert data_empty["cards"] == []
        assert data_empty["relaxation_message"]
        assert len(data_empty["relax_actions"]) >= 1

        # 3. Phase 6 piracy guardrail
        res_piracy = client.post(
            "/api/chat",
            json={"query": "Where can I download Pushpa 2 torrent for free?"},
        )
        assert res_piracy.status_code == 200
        data_piracy = res_piracy.json()
        assert data_piracy["allowed"] is False
        assert data_piracy["guardrail_reason"] == "piracy"
        assert data_piracy["cards"] == []
