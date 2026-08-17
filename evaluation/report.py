"""Markdown / CSV / JSON report writers."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _fmt(v: Any) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:.4f}"
    return str(v)


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(path: Path, rows: List[Dict[str, Any]], *, empty_headers: Optional[List[str]] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        if empty_headers:
            with path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=empty_headers)
                writer.writeheader()
        else:
            path.write_text("", encoding="utf-8")
        return
    # union of keys
    keys: List[str] = []
    seen = set()
    for row in rows:
        for k in row.keys():
            if k not in seen:
                seen.add(k)
                keys.append(k)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = {}
            for k, v in row.items():
                if isinstance(v, (list, dict)):
                    flat[k] = json.dumps(v, ensure_ascii=False)
                else:
                    flat[k] = v
            writer.writerow(flat)


def write_markdown(path: Path, report: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    meta = report.get("meta") or {}
    lines.append("# Retrieval Evaluation Report (P17)")
    lines.append("")
    lines.append(f"- Generated: `{meta.get('generated_at', '')}`")
    lines.append(f"- Mode: `{meta.get('mode', '')}`")
    lines.append(f"- Samples: `{meta.get('n_samples', 0)}`")
    lines.append(f"- Dataset: `{meta.get('dataset', '')}`")
    lines.append("")

    for stage in ("planner", "hybrid", "rerank", "llm", "latency"):
        block = report.get("aggregates", {}).get(stage) or {}
        lines.append(f"## {stage.upper()}")
        lines.append("")
        if not block:
            lines.append("_No data_")
            lines.append("")
            continue
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        for k, v in block.items():
            lines.append(f"| `{k}` | {_fmt(v)} |")
        lines.append("")

    lines.append("## Per-sample summary")
    lines.append("")
    lines.append("| id | hybrid recall@5 | CE mrr_after | LLM ctx coverage | error |")
    lines.append("|---|---:|---:|---:|---|")
    for row in report.get("per_sample") or []:
        lines.append(
            "| {id} | {r5} | {mrr} | {ctx} | {err} |".format(
                id=row.get("id"),
                r5=_fmt(row.get("hybrid_recall@5")),
                mrr=_fmt(row.get("rerank_mrr_after")),
                ctx=_fmt(row.get("llm_context_coverage")),
                err=(row.get("error") or "")[:60],
            )
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def build_report_payload(
    *,
    dataset: str,
    mode: str,
    aggregates: Dict[str, Any],
    per_sample: List[Dict[str, Any]],
    stages: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, Any]:
    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": mode,
            "dataset": dataset,
            "n_samples": len(per_sample),
            "framework": "evaluation/P17",
        },
        "aggregates": aggregates,
        "per_sample": per_sample,
        "stages": stages,
    }


def write_all_reports(
    out_dir: Path,
    report: Dict[str, Any],
) -> Dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out_dir / "evaluation_report.json",
        "md": out_dir / "evaluation_report.md",
        "csv_summary": out_dir / "per_sample.csv",
        "csv_hybrid": out_dir / "hybrid_per_sample.csv",
        "csv_rerank": out_dir / "rerank_per_sample.csv",
        "csv_planner": out_dir / "planner_per_sample.csv",
        "csv_llm": out_dir / "llm_per_sample.csv",
    }
    write_json(paths["json"], report)
    write_markdown(paths["md"], report)
    write_csv(paths["csv_summary"], report.get("per_sample") or [])
    stages = report.get("stages") or {}
    write_csv(paths["csv_hybrid"], stages.get("hybrid") or [])
    write_csv(paths["csv_rerank"], stages.get("rerank") or [])
    write_csv(paths["csv_planner"], stages.get("planner") or [])
    write_csv(paths["csv_llm"], stages.get("llm") or [])
    return paths
