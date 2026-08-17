"""Benchmark dataset loading / validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


REQUIRED_FIELDS = ("id", "question", "expected_articles")


def default_dataset_path() -> Path:
    return Path(__file__).resolve().parent / "datasets" / "benchmark_questions.json"


def load_benchmark(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = Path(path) if path else default_dataset_path()
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Benchmark must be a JSON list: {path}")
    samples: List[Dict[str, Any]] = []
    for i, row in enumerate(raw):
        if not isinstance(row, dict):
            raise ValueError(f"Sample {i} is not an object")
        for field in REQUIRED_FIELDS:
            if field not in row:
                raise ValueError(f"Sample {i} missing field '{field}'")
        q = str(row["question"] or "").strip()
        if not q:
            raise ValueError(f"Sample {i} has empty question")
        arts = row.get("expected_articles") or []
        if not isinstance(arts, list) or not arts:
            raise ValueError(f"Sample {i} needs non-empty expected_articles")
        samples.append(
            {
                "id": str(row["id"]),
                "question": q,
                "expected_articles": list(arts),
                "expected_collection": row.get("expected_collection") or "",
                "expected_domain": row.get("expected_domain") or "",
                "expected_tags": list(row.get("expected_tags") or []),
                "expected_cadre": row.get("expected_cadre") or "",
                "guidance_answers": dict(row.get("guidance_answers") or {}),
                "years": list(row["years"]) if isinstance(row.get("years"), list) else None,
                "notes": str(row.get("notes") or ""),
                "skip_llm": bool(row.get("skip_llm", False)),
            }
        )
    return samples


def filter_samples(
    samples: Sequence[Dict[str, Any]],
    *,
    ids: Optional[Sequence[str]] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    out = list(samples)
    if ids:
        want = set(ids)
        out = [s for s in out if s["id"] in want]
    if limit is not None:
        out = out[: max(0, int(limit))]
    return out
