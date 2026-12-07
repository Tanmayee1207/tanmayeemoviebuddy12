from pathlib import Path


def test_core_imports():
    import chromadb  # noqa: F401
    import dotenv  # noqa: F401
    import fastapi  # noqa: F401
    import fastembed  # noqa: F401
    import groq  # noqa: F401
    import openpyxl  # noqa: F401


def test_dataset_exists():
    dataset = Path("data/movie_buddy_starter_3000.xlsx")
    assert dataset.exists(), "Dataset file not found"


def test_gitignore_hides_env():
    gitignore = Path(".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore.splitlines()
