"""Evaluation runner — orchestrates planner / hybrid / CE / LLM metrics."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

# Ensure repo root on path when run as script
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from evaluation.dataset import default_dataset_path, filter_samples, load_benchmark
from evaluation.html_report import write_html
from evaluation.llm_eval import aggregate_llm, evaluate_llm
from evaluation.metrics import average
from evaluation.pipeline_probe import probe_sample
from evaluation.planner_eval import aggregate_planner, evaluate_planner
from evaluation.report import build_report_payload, write_all_reports
from evaluation.rerank_eval import aggregate_rerank, evaluate_rerank
from evaluation.retrieval_eval import aggregate_hybrid, evaluate_hybrid


def run_evaluation(
    *,
    dataset_path: Optional[Path] = None,
    out_dir: Optional[Path] = None,
    offline: bool = False,
    limit: Optional[int] = None,
    ids: Optional[Sequence[str]] = None,
    run_llm: bool = False,
    html: bool = True,
) -> Dict[str, Any]:
    dataset_path = Path(dataset_path) if dataset_path else default_dataset_path()
    out_dir = Path(out_dir) if out_dir else (_ROOT / "evaluation" / "outputs")
    samples = filter_samples(load_benchmark(dataset_path), ids=ids, limit=limit)

    planner_rows: List[Dict[str, Any]] = []
    hybrid_rows: List[Dict[str, Any]] = []
    rerank_rows: List[Dict[str, Any]] = []
    llm_rows: List[Dict[str, Any]] = []
    per_sample: List[Dict[str, Any]] = []

    for sample in samples:
        probe = probe_sample(sample, offline=offline, run_llm=run_llm)
        p = evaluate_planner(probe, sample)
        h = evaluate_hybrid(probe, sample)
        r = evaluate_rerank(probe, sample)
        l = evaluate_llm(probe, sample)
        planner_rows.append(p)
        hybrid_rows.append(h)
        rerank_rows.append(r)
        llm_rows.append(l)
        per_sample.append(
            {
                "id": sample["id"],
                "question": sample["question"],
                "hybrid_recall@5": h.get("recall@5"),
                "hybrid_mrr": h.get("mrr"),
                "rerank_mrr_after": r.get("mrr_after"),
                "rerank_mrr_improvement": r.get("mrr_improvement"),
                "llm_context_coverage": l.get("context_coverage"),
                "expected_article_used": l.get("expected_article_used"),
                "planner_latency_ms": p.get("planner_latency_ms"),
                "hybrid_latency_ms": h.get("hybrid_latency_ms"),
                "total_latency_ms": probe.timings.total_ms,
                "error": probe.error,
            }
        )

    aggregates = {
        "planner": aggregate_planner(planner_rows),
        "hybrid": aggregate_hybrid(hybrid_rows),
        "rerank": aggregate_rerank(rerank_rows),
        "llm": aggregate_llm(llm_rows),
        "latency": {
            "avg_planner_ms": average(r.get("planner_latency_ms") for r in per_sample),
            "avg_hybrid_ms": average(r.get("hybrid_latency_ms") for r in per_sample),
            "avg_total_ms": average(r.get("total_latency_ms") for r in per_sample),
            "n": len(per_sample),
        },
    }

    report = build_report_payload(
        dataset=str(dataset_path),
        mode="offline" if offline else "live",
        aggregates=aggregates,
        per_sample=per_sample,
        stages={
            "planner": planner_rows,
            "hybrid": hybrid_rows,
            "rerank": rerank_rows,
            "llm": llm_rows,
        },
    )
    paths = write_all_reports(out_dir, report)
    if html:
        paths["html"] = write_html(out_dir / "evaluation_report.html", report)
    report["output_paths"] = {k: str(v) for k, v in paths.items()}
    return report


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="P17 retrieval evaluation framework (production pipeline read-only)."
    )
    p.add_argument(
        "--dataset",
        type=Path,
        default=None,
        help="Path to benchmark_questions.json",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory for reports",
    )
    p.add_argument(
        "--offline",
        action="store_true",
        help="Synthetic probes (no Qdrant / models) for framework smoke tests",
    )
    p.add_argument("--limit", type=int, default=None, help="Max samples")
    p.add_argument("--ids", nargs="*", default=None, help="Filter sample ids")
    p.add_argument(
        "--run-llm",
        action="store_true",
        help="Reserved; deterministic LLM metrics use prepared context (no GPT)",
    )
    p.add_argument("--no-html", action="store_true", help="Skip HTML dashboard")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    report = run_evaluation(
        dataset_path=args.dataset,
        out_dir=args.out,
        offline=args.offline,
        limit=args.limit,
        ids=args.ids,
        run_llm=args.run_llm,
        html=not args.no_html,
    )
    print(f"Evaluated {report['meta']['n_samples']} samples ({report['meta']['mode']})")
    for name, path in (report.get("output_paths") or {}).items():
        print(f"  {name}: {path}")
    hyb = report["aggregates"]["hybrid"]
    print(
        "Hybrid recall@5={r5} mrr={mrr} | CE mrr_after={ce}".format(
            r5=hyb.get("recall@5"),
            mrr=hyb.get("mrr"),
            ce=(report["aggregates"]["rerank"] or {}).get("mrr_after"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
