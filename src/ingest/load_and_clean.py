"""Phase 1: Load and clean all sheets from data/movie_buddy_starter_3000.xlsx."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import openpyxl

DATASET_PATH = Path("data/movie_buddy_starter_3000.xlsx")
PROCESSED_DIR = Path("data/processed")


def _clean_cell(value: Any) -> Any:
    """Strip string whitespace and normalize empty strings to None."""
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return value


def _read_sheet_rows(ws: openpyxl.worksheet.worksheet.Worksheet) -> list[dict[str, Any]]:
    """Read a worksheet into a list of dicts keyed by the header row."""
    rows_iter = ws.iter_rows(values_only=True)
    try:
        raw_headers = next(rows_iter)
    except StopIteration:
        return []

    headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(raw_headers)]
    records: list[dict[str, Any]] = []
    for row in rows_iter:
        if all(cell is None or (isinstance(cell, str) and not cell.strip()) for cell in row):
            continue
        record = {headers[i]: _clean_cell(row[i] if i < len(row) else None) for i in range(len(headers))}
        records.append(record)
    return records


def load_and_clean(
    dataset_path: Path = DATASET_PATH,
    output_dir: Path = PROCESSED_DIR,
) -> dict[str, Any]:
    """Load all sheets, apply Data dictionary cleaning rules, and save to data/processed."""
    wb = openpyxl.load_workbook(dataset_path, read_only=True, data_only=True)
    sheet_names = wb.sheetnames

    raw_sheets: dict[str, list[dict[str, Any]]] = {}
    for name in sheet_names:
        raw_sheets[name] = _read_sheet_rows(wb[name])
    wb.close()

    # Clean Titles sheet
    titles = raw_sheets.get("Titles", [])
    for row in titles:
        if not row.get("certification_in"):
            row["certification_in"] = "Unknown"
        if row.get("free_to_watch") is not None:
            val = row["free_to_watch"]
            if isinstance(val, str):
                row["free_to_watch"] = val.strip().upper() == "TRUE"
            else:
                row["free_to_watch"] = bool(val)
        if row.get("has_plot") is not None:
            val = row["has_plot"]
            if isinstance(val, str):
                row["has_plot"] = val.strip().upper() == "TRUE"
            else:
                row["has_plot"] = bool(val)

    # Clean Where to watch sheet and index by title_id
    where_to_watch = raw_sheets.get("Where to watch", [])
    watch_by_title: dict[str, list[dict[str, Any]]] = {}
    for row in where_to_watch:
        # Ensure platform_group is populated for filtering
        if not row.get("platform_group") and row.get("platform"):
            row["platform_group"] = row["platform"]
        tid = row.get("title_id")
        if tid:
            watch_by_title.setdefault(tid, []).append(
                {
                    "platform": row.get("platform"),
                    "platform_group": row.get("platform_group"),
                    "access_type": row.get("access_type"),
                    "region": row.get("region"),
                    "as_of": str(row["as_of"]) if row.get("as_of") is not None else None,
                }
            )

    # Build joined catalog
    catalog: list[dict[str, Any]] = []
    for row in titles:
        tid = row.get("title_id")
        entry = dict(row)
        entry["where_to_watch"] = watch_by_title.get(tid, [])
        catalog.append(entry)

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "titles_cleaned.json").write_text(
        json.dumps(titles, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    (output_dir / "where_to_watch_cleaned.json").write_text(
        json.dumps(where_to_watch, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    (output_dir / "catalog.json").write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    (output_dir / "data_dictionary.json").write_text(
        json.dumps(raw_sheets.get("Data dictionary", []), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    (output_dir / "sources_and_credits.json").write_text(
        json.dumps(raw_sheets.get("Sources and credits", []), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    return {
        "sheets": {name: len(rows) for name, rows in raw_sheets.items()},
        "catalog_count": len(catalog),
        "sample_rows": catalog[:5],
    }


if __name__ == "__main__":
    summary = load_and_clean()
    print("Sheet row counts:")
    for sheet, count in summary["sheets"].items():
        print(f"  - {sheet}: {count}")
    print(f"Joined catalog count: {summary['catalog_count']}")
    print("\nSample rows (first 3):")
    for i, item in enumerate(summary["sample_rows"][:3], start=1):
        print(
            f"  {i}. [{item.get('title_id')}] {item.get('title')} ({item.get('release_year')}, "
            f"{item.get('type')}, {item.get('language')}) | cert={item.get('certification_in')} | "
            f"watch_options={len(item.get('where_to_watch', []))}"
        )
