"""Optional HTML dashboard for evaluation aggregates."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Dict


def _fmt(v: Any) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:.4f}"
    return html.escape(str(v))


def write_html(path: Path, report: Dict[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = report.get("meta") or {}
    aggregates = report.get("aggregates") or {}

    sections = []
    for stage in ("planner", "hybrid", "rerank", "llm", "latency"):
        block = aggregates.get(stage) or {}
        rows = "".join(
            f"<tr><td><code>{html.escape(str(k))}</code></td><td>{_fmt(v)}</td></tr>"
            for k, v in block.items()
        )
        sections.append(
            f"<section><h2>{html.escape(stage.upper())}</h2>"
            f"<table><thead><tr><th>Metric</th><th>Value</th></tr></thead>"
            f"<tbody>{rows or '<tr><td colspan=2>No data</td></tr>'}</tbody></table>"
            f"</section>"
        )

    sample_rows = []
    for row in report.get("per_sample") or []:
        sample_rows.append(
            "<tr>"
            f"<td>{html.escape(str(row.get('id')))}</td>"
            f"<td>{_fmt(row.get('hybrid_recall@5'))}</td>"
            f"<td>{_fmt(row.get('rerank_mrr_after'))}</td>"
            f"<td>{_fmt(row.get('llm_context_coverage'))}</td>"
            f"<td>{html.escape(str(row.get('error') or '')[:80])}</td>"
            "</tr>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>P17 Retrieval Evaluation</title>
  <style>
    body {{ font-family: Georgia, serif; margin: 2rem; background: #f7f4ef; color: #1c1917; }}
    h1 {{ letter-spacing: 0.02em; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0 2rem; background: #fff; }}
    th, td {{ border: 1px solid #d6d3d1; padding: 0.45rem 0.6rem; text-align: left; }}
    th {{ background: #e7e5e4; }}
    code {{ font-family: ui-monospace, Consolas, monospace; font-size: 0.9em; }}
    .meta {{ color: #57534e; margin-bottom: 1.5rem; }}
  </style>
</head>
<body>
  <h1>Retrieval Evaluation Dashboard</h1>
  <div class="meta">
    Generated: {_fmt(meta.get('generated_at'))}<br/>
    Mode: <code>{_fmt(meta.get('mode'))}</code> ·
    Samples: {_fmt(meta.get('n_samples'))} ·
    Dataset: <code>{_fmt(meta.get('dataset'))}</code>
  </div>
  {''.join(sections)}
  <section>
    <h2>Per-sample</h2>
    <table>
      <thead><tr><th>ID</th><th>Hybrid R@5</th><th>CE MRR</th><th>LLM ctx</th><th>Error</th></tr></thead>
      <tbody>{''.join(sample_rows) or '<tr><td colspan=5>No samples</td></tr>'}</tbody>
    </table>
  </section>
</body>
</html>
"""
    path.write_text(doc, encoding="utf-8")
    return path
