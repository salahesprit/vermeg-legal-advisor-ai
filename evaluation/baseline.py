"""P18 baseline validation — failure taxonomy + frozen baseline reports.

Evaluation package only. Does not modify production retrieval.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from evaluation.dataset import default_dataset_path, filter_samples, load_benchmark
from evaluation.html_report import write_html
from evaluation.ids import gold_id_set, ids_match
from evaluation.llm_eval import aggregate_llm, evaluate_llm
from evaluation.metrics import average
from evaluation.pipeline_probe import ProbeResult, probe_sample
from evaluation.planner_eval import aggregate_planner, evaluate_planner
from evaluation.report import write_csv, write_json
from evaluation.rerank_eval import aggregate_rerank, evaluate_rerank
from evaluation.retrieval_eval import aggregate_hybrid, evaluate_hybrid

FAILURE_CATEGORIES = (
    "Planner routing error",
    "Planner expansion missing",
    "Wrong collection",
    "Hybrid retrieval miss",
    "CrossEncoder ranking error",
    "Expected article retrieved too low",
    "Context trimming",
    "Dataset annotation issue",
    "Unknown",
)

SUCCESS_RECALL_AT = 5
SUCCESS_MRR_FLOOR = 0.34  # roughly first-hit in top-3


def _bar(pct: float, width: int = 20) -> str:
    pct = max(0.0, min(1.0, float(pct or 0.0)))
    filled = int(round(pct * width))
    return "█" * filled + "░" * (width - filled)


def _pct(v: Optional[float]) -> str:
    if v is None:
        return "n/a"
    return f"{100.0 * float(v):.1f}%"


def _fmt(v: Any) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:.4f}"
    return str(v)


def classify_failure(
    sample: Dict[str, Any],
    probe: ProbeResult,
    planner: Dict[str, Any],
    hybrid: Dict[str, Any],
    rerank: Dict[str, Any],
    llm: Dict[str, Any],
) -> Tuple[str, str]:
    """Return (category, reason). Exactly one category for failures."""
    if probe.error:
        err = probe.error.lower()
        if "timeout" in err or "connection" in err or "qdrant" in err:
            return "Unknown", f"infra error: {probe.error[:120]}"
        return "Unknown", f"probe error: {probe.error[:120]}"

    gold = gold_id_set(sample.get("expected_articles") or [])
    if not gold:
        return "Dataset annotation issue", "empty expected_articles"

    # Planner routing / expansion
    if sample.get("expected_domain") and not planner.get("domain_match"):
        return "Planner routing error", "expected_domain not in plan.domains"
    if sample.get("expected_cadre") and not planner.get("cadre_match"):
        return "Planner routing error", "expected_cadre != plan.cadre_key"
    tag_cov = planner.get("tag_coverage")
    if tag_cov is not None and tag_cov < 0.34 and (sample.get("expected_tags") or []):
        return "Planner expansion missing", f"tag_coverage={tag_cov:.2f}"

    if sample.get("expected_collection") and not hybrid.get("collection_match"):
        return "Wrong collection", "expected_collection not seen in top retrieved"

    hit5 = float(hybrid.get("hit_rate@5") or 0.0)
    recall5 = float(hybrid.get("recall@5") or 0.0)
    mrr_h = float(hybrid.get("mrr") or 0.0)
    mrr_after = float(rerank.get("mrr_after") or 0.0)
    mrr_before = float(rerank.get("mrr_before") or 0.0)
    after_rank = rerank.get("after_first_hit_rank")
    before_rank = rerank.get("before_first_hit_rank")

    # Hybrid miss: no gold in hybrid/pre pool top-10 and after pool
    hit10 = float(hybrid.get("hit_rate@10") or 0.0)
    after_hit = float(rerank.get("after_hit_rate@10") or rerank.get("after_hit_rate@5") or 0.0)
    if hit10 < 1.0 and after_hit < 1.0 and float(llm.get("context_coverage") or 0.0) <= 0.0:
        return "Hybrid retrieval miss", "no expected article in hybrid/CE/LLM pools"

    # CE ranking: gold present before but worse/lost after, or present after but low
    if before_rank is not None and (after_rank is None or after_rank > before_rank):
        if mrr_after + 1e-9 < mrr_before:
            return "CrossEncoder ranking error", (
                f"first-hit rank {before_rank}→{after_rank}, mrr {mrr_before:.3f}→{mrr_after:.3f}"
            )

    if after_rank is not None and after_rank > SUCCESS_RECALL_AT:
        return "Expected article retrieved too low", f"first relevant rank after CE = {after_rank}"

    # Context trimming: present after CE but missing from LLM prepare
    if float(rerank.get("after_hit_rate@10") or mrr_after or 0.0) > 0 and not llm.get(
        "expected_article_used"
    ):
        if float(llm.get("context_coverage") or 0.0) < float(rerank.get("after_recall@5") or 0.0):
            return "Context trimming", "gold in CE pool but missing/reduced in LLM context"

    # Soft success gates failed without clear taxonomy
    if hit5 < 1.0 or recall5 < 0.5 or mrr_after < SUCCESS_MRR_FLOOR:
        if hit5 < 1.0:
            return "Hybrid retrieval miss", f"hit_rate@5={hit5}"
        if mrr_after < mrr_before:
            return "CrossEncoder ranking error", f"mrr_after={mrr_after:.3f} < mrr_before"
        if after_rank and after_rank > 3:
            return "Expected article retrieved too low", f"rank={after_rank}"
        return "Unknown", "below success thresholds without sharper signal"

    if not llm.get("expected_article_used") and float(llm.get("context_coverage") or 0) < 0.5:
        return "Context trimming", "LLM context coverage low"

    return "Unknown", "failed soft gates"


def is_success(
    hybrid: Dict[str, Any],
    rerank: Dict[str, Any],
    llm: Dict[str, Any],
    planner: Dict[str, Any],
) -> bool:
    if planner.get("expected_domain") and not planner.get("domain_match"):
        return False
    if planner.get("expected_cadre") and not planner.get("cadre_match"):
        return False
    if float(hybrid.get("hit_rate@5") or 0.0) < 1.0:
        return False
    if float(rerank.get("mrr_after") or 0.0) < SUCCESS_MRR_FLOOR:
        return False
    # LLM context optional soft check when articles prepared
    if llm.get("n_llm_articles", 0) and float(llm.get("context_coverage") or 0.0) <= 0.0:
        return False
    return True


def _context_preview(articles: Sequence[Dict[str, Any]], limit: int = 5) -> List[Dict[str, Any]]:
    out = []
    for a in list(articles)[:limit]:
        year, num = a.get("fiscal_year"), a.get("article_number")
        if year is not None and num is not None:
            aid: Any = f"{year}-{num}"
        else:
            aid = a.get("article_label") or a.get("article")
        out.append(
            {
                "article_id": aid,
                "collection": a.get("_collection") or a.get("collection"),
                "rerank_score": a.get("rerank_score"),
                "rrf_score": a.get("rrf_score"),
                "theme": (str(a.get("theme") or "")[:120]),
            }
        )
    return out


def build_sample_record(
    sample: Dict[str, Any],
    probe: ProbeResult,
    planner: Dict[str, Any],
    hybrid: Dict[str, Any],
    rerank: Dict[str, Any],
    llm: Dict[str, Any],
) -> Dict[str, Any]:
    success = is_success(hybrid, rerank, llm, planner) and not probe.error
    failure_category = ""
    failure_reason = ""
    if not success:
        failure_category, failure_reason = classify_failure(
            sample, probe, planner, hybrid, rerank, llm
        )

    dbg = (probe.intent or {}).get("_debug") or {}
    collections = hybrid.get("collections_top") or []

    return {
        "id": sample["id"],
        "question": sample["question"],
        "success": success,
        "failure_category": failure_category,
        "failure_reason": failure_reason,
        "notes": sample.get("notes") or "",
        "expected_domain": sample.get("expected_domain"),
        "expected_cadre": sample.get("expected_cadre"),
        "expected_collection": sample.get("expected_collection"),
        "expected_tags": sample.get("expected_tags") or [],
        "expected_articles": sample.get("expected_articles") or [],
        "planner_output": {
            "primary_query": planner.get("primary_query"),
            "derived_search_query": planner.get("derived_search_query"),
            "domains": planner.get("domains"),
            "cadre_key": planner.get("cadre_key"),
            "intention_phrases": planner.get("intention_phrases"),
            "domain_match": planner.get("domain_match"),
            "cadre_match": planner.get("cadre_match"),
            "tag_coverage": planner.get("tag_coverage"),
        },
        "derived_search_query": planner.get("derived_search_query"),
        "detected_domain": planner.get("primary_domain") or (planner.get("domains") or [None])[0],
        "detected_cadre": planner.get("cadre_key"),
        "collections_queried": collections,
        "retrieved_before_rerank": hybrid.get("predicted_ids")
        if probe.pre_rerank
        else rerank.get("before_ids"),
        "retrieved_after_rerank": rerank.get("after_ids"),
        "recall@5": hybrid.get("recall@5"),
        "recall@10": hybrid.get("recall@10"),
        "mrr_hybrid": hybrid.get("mrr"),
        "mrr_after_ce": rerank.get("mrr_after"),
        "hit@5": hybrid.get("hit_rate@5"),
        "ce_improvement": rerank.get("mrr_improvement"),
        "first_relevant_rank_before": rerank.get("before_first_hit_rank"),
        "first_relevant_rank_after": rerank.get("after_first_hit_rank"),
        "llm_context_articles": llm.get("context_article_ids"),
        "llm_context_coverage": llm.get("context_coverage"),
        "llm_expected_article_used": llm.get("expected_article_used"),
        "context_sent_to_llm_preview": _context_preview(probe.llm_articles),
        "planner_latency_ms": probe.timings.planner_ms,
        "hybrid_latency_ms": probe.timings.hybrid_ms,
        "total_latency_ms": probe.timings.total_ms,
        "error": probe.error,
        "offline": probe.offline,
        "debug_keys": sorted(dbg.keys()),
    }


def _distribution(values: Sequence[float], bins: Sequence[float]) -> Dict[str, int]:
    counts = {f"<{bins[0]}": 0}
    for i in range(len(bins) - 1):
        counts[f"[{bins[i]},{bins[i+1]})"] = 0
    counts[f">={bins[-1]}"] = 0
    for v in values:
        if v is None:
            continue
        x = float(v)
        if x < bins[0]:
            counts[f"<{bins[0]}"] += 1
        elif x >= bins[-1]:
            counts[f">={bins[-1]}"] += 1
        else:
            for i in range(len(bins) - 1):
                if bins[i] <= x < bins[i + 1]:
                    counts[f"[{bins[i]},{bins[i+1]})"] += 1
                    break
    return counts


def build_statistics(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(records) or 1
    successes = [r for r in records if r.get("success")]
    failures = [r for r in records if not r.get("success")]

    fail_cat = Counter(r.get("failure_category") or "Unknown" for r in failures)
    domain_fail = Counter(
        (r.get("expected_domain") or "unknown") for r in failures
    )
    theme_fail = Counter()
    for r in failures:
        for t in r.get("expected_tags") or ["(none)"]:
            theme_fail[str(t)] += 1

    missing = Counter()
    wrong = Counter()
    for r in records:
        gold = set(str(x) for x in (r.get("expected_articles") or []))
        after = [str(x) for x in (r.get("retrieved_after_rerank") or [])]
        # missing gold
        for g in gold:
            if not any(ids_match(p, gold_id_set([g])) for p in after[:10]):
                missing[g] += 1
        for p in after[:5]:
            if not any(ids_match(p, gold_id_set([g])) for g in gold):
                wrong[p] += 1

    ranks = [
        float(r["first_relevant_rank_after"])
        for r in records
        if r.get("first_relevant_rank_after") is not None
    ]
    latencies = [float(r.get("total_latency_ms") or 0.0) for r in records]

    return {
        "n": len(records),
        "n_success": len(successes),
        "n_failure": len(failures),
        "success_rate": len(successes) / n,
        "planner_success_pct": average(
            1.0
            if (r.get("planner_output") or {}).get("domain_match", True)
            and (r.get("planner_output") or {}).get("cadre_match", True)
            else 0.0
            for r in records
        ),
        "avg_hybrid_recall@5": average(r.get("recall@5") for r in records),
        "avg_hybrid_mrr": average(r.get("mrr_hybrid") for r in records),
        "avg_ce_mrr_after": average(r.get("mrr_after_ce") for r in records),
        "avg_ce_improvement": average(r.get("ce_improvement") for r in records),
        "avg_llm_context_coverage": average(r.get("llm_context_coverage") for r in records),
        "avg_first_relevant_rank": average(ranks) if ranks else None,
        "avg_planner_latency_ms": average(r.get("planner_latency_ms") for r in records),
        "avg_hybrid_latency_ms": average(r.get("hybrid_latency_ms") for r in records),
        "avg_total_latency_ms": average(latencies),
        "failure_category_counts": dict(fail_cat),
        "top_failing_domains": domain_fail.most_common(10),
        "top_failing_themes": theme_fail.most_common(15),
        "most_frequent_missing_articles": missing.most_common(15),
        "most_frequent_wrong_articles": wrong.most_common(15),
        "latency_distribution_ms": _distribution(
            latencies, bins=(10, 50, 100, 500, 2000, 10000)
        ),
        "recall5_distribution": _distribution(
            [float(r.get("recall@5") or 0.0) for r in records],
            bins=(0.0, 0.25, 0.5, 0.75, 1.0),
        ),
        "ce_gain_distribution": _distribution(
            [float(r.get("ce_improvement") or 0.0) for r in records],
            bins=(-1.0, -0.25, 0.0, 0.25, 0.5, 1.0),
        ),
    }


def write_baseline_markdown(
    path: Path,
    *,
    mode: str,
    stats: Dict[str, Any],
    records: Sequence[Dict[str, Any]],
    aggregates: Dict[str, Any],
) -> None:
    lines: List[str] = []
    lines.append(f"# Baseline Summary ({mode})")
    lines.append("")
    lines.append(f"- Generated: `{datetime.now(timezone.utc).isoformat()}`")
    lines.append(f"- Samples: **{stats.get('n')}**")
    lines.append(
        f"- Success: **{stats.get('n_success')}** / {stats.get('n')} "
        f"({_pct(stats.get('success_rate'))})"
    )
    lines.append("")
    lines.append("## Visual summaries")
    lines.append("")
    ps = float(stats.get("planner_success_pct") or 0)
    r5 = float(stats.get("avg_hybrid_recall@5") or 0)
    ce = float(stats.get("avg_ce_improvement") or 0)
    # normalize CE gain for bar display around [-1,1] → [0,1]
    ce_bar = (ce + 1.0) / 2.0
    lines.append(f"- Planner success   `{_bar(ps)}` {_pct(ps)}")
    lines.append(f"- Hybrid Recall@5   `{_bar(r5)}` {_fmt(r5)}")
    lines.append(f"- CrossEncoder gain `{_bar(ce_bar)}` ΔMRR={_fmt(ce)}")
    lines.append("")
    lines.append("### Latency distribution (ms)")
    lines.append("")
    for bucket, count in (stats.get("latency_distribution_ms") or {}).items():
        lines.append(f"- `{bucket}`: {count} `{_bar(count / max(1, stats['n']), 12)}`")
    lines.append("")
    lines.append("### Failure distribution")
    lines.append("")
    fail_n = max(1, int(stats.get("n_failure") or 0))
    for cat, count in sorted(
        (stats.get("failure_category_counts") or {}).items(),
        key=lambda kv: (-kv[1], kv[0]),
    ):
        lines.append(f"- **{cat}**: {count} `{_bar(count / fail_n, 12)}`")
    if not stats.get("failure_category_counts"):
        lines.append("- _(none)_")
    lines.append("")

    lines.append("## Aggregate metrics")
    lines.append("")
    for stage in ("planner", "hybrid", "rerank", "llm", "latency"):
        block = aggregates.get(stage) or {}
        lines.append(f"### {stage}")
        lines.append("")
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        for k, v in block.items():
            lines.append(f"| `{k}` | {_fmt(v)} |")
        lines.append("")

    lines.append("## Tables")
    lines.append("")
    lines.append("### Top failing domains")
    lines.append("")
    for d, c in stats.get("top_failing_domains") or []:
        lines.append(f"- `{d}`: {c}")
    if not stats.get("top_failing_domains"):
        lines.append("- _(none)_")
    lines.append("")
    lines.append("### Top failing legal themes")
    lines.append("")
    for t, c in stats.get("top_failing_themes") or []:
        lines.append(f"- `{t}`: {c}")
    if not stats.get("top_failing_themes"):
        lines.append("- _(none)_")
    lines.append("")
    lines.append("### Most frequent missing articles")
    lines.append("")
    for a, c in stats.get("most_frequent_missing_articles") or []:
        lines.append(f"- `{a}`: {c}")
    if not stats.get("most_frequent_missing_articles"):
        lines.append("- _(none)_")
    lines.append("")
    lines.append("### Most frequent wrongly retrieved articles")
    lines.append("")
    for a, c in stats.get("most_frequent_wrong_articles") or []:
        lines.append(f"- `{a}`: {c}")
    if not stats.get("most_frequent_wrong_articles"):
        lines.append("- _(none)_")
    lines.append("")
    lines.append(
        f"**Average first relevant rank (after CE):** "
        f"`{_fmt(stats.get('avg_first_relevant_rank'))}`"
    )
    lines.append("")

    lines.append("## Per-question detail")
    lines.append("")
    for r in records:
        lines.append(f"### `{r['id']}` — {'PASS' if r['success'] else 'FAIL'}")
        lines.append("")
        lines.append(f"- **Question:** {r['question']}")
        lines.append(f"- **derived_search_query:** `{r.get('derived_search_query')}`")
        lines.append(f"- **Domain:** `{r.get('detected_domain')}` (expected `{r.get('expected_domain')}`)")
        lines.append(f"- **Cadre:** `{r.get('detected_cadre')}` (expected `{r.get('expected_cadre')}`)")
        lines.append(f"- **Collections:** `{r.get('collections_queried')}`")
        lines.append(f"- **Before rerank:** `{r.get('retrieved_before_rerank')}`")
        lines.append(f"- **After rerank:** `{r.get('retrieved_after_rerank')}`")
        lines.append(f"- **Expected:** `{r.get('expected_articles')}`")
        lines.append(
            f"- **Recall@5:** {_fmt(r.get('recall@5'))} · **MRR(CE):** {_fmt(r.get('mrr_after_ce'))} · "
            f"**Hit@5:** {_fmt(r.get('hit@5'))} · **CE ΔMRR:** {_fmt(r.get('ce_improvement'))}"
        )
        lines.append(f"- **LLM context ids:** `{r.get('llm_context_articles')}`")
        if not r["success"]:
            lines.append(
                f"- **Failure:** **{r.get('failure_category')}** — {r.get('failure_reason')}"
            )
        if r.get("error"):
            lines.append(f"- **Error:** `{r.get('error')}`")
        lines.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def write_stats_csv(path: Path, stats: Dict[str, Any]) -> None:
    rows = []
    for k, v in stats.items():
        if isinstance(v, (list, dict)):
            rows.append({"metric": k, "value": json.dumps(v, ensure_ascii=False)})
        else:
            rows.append({"metric": k, "value": v})
    write_csv(path, rows)


def run_baseline(
    *,
    dataset_path: Optional[Path] = None,
    out_dir: Optional[Path] = None,
    offline: bool = False,
    limit: Optional[int] = None,
    ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    dataset_path = Path(dataset_path) if dataset_path else default_dataset_path()
    mode = "offline" if offline else "live"
    out_dir = Path(out_dir) if out_dir else (_ROOT / "evaluation" / "outputs" / f"baseline_{mode}")
    out_dir.mkdir(parents=True, exist_ok=True)

    samples = filter_samples(load_benchmark(dataset_path), ids=ids, limit=limit)
    records: List[Dict[str, Any]] = []
    planner_rows: List[Dict[str, Any]] = []
    hybrid_rows: List[Dict[str, Any]] = []
    rerank_rows: List[Dict[str, Any]] = []
    llm_rows: List[Dict[str, Any]] = []

    for sample in samples:
        probe = probe_sample(sample, offline=offline, run_llm=False)
        p = evaluate_planner(probe, sample)
        h = evaluate_hybrid(probe, sample)
        r = evaluate_rerank(probe, sample)
        l = evaluate_llm(probe, sample)
        # enrich hybrid predicted_ids from pre_rerank when available
        if probe.pre_rerank:
            from evaluation.ids import article_ids_from_payloads

            h = dict(h)
            h["predicted_ids"] = article_ids_from_payloads(probe.pre_rerank)
        planner_rows.append(p)
        hybrid_rows.append(h)
        rerank_rows.append(r)
        llm_rows.append(l)
        records.append(build_sample_record(sample, probe, p, h, r, l))

    aggregates = {
        "planner": aggregate_planner(planner_rows),
        "hybrid": aggregate_hybrid(hybrid_rows),
        "rerank": aggregate_rerank(rerank_rows),
        "llm": aggregate_llm(llm_rows),
        "latency": {
            "avg_planner_ms": average(r.get("planner_latency_ms") for r in records),
            "avg_hybrid_ms": average(r.get("hybrid_latency_ms") for r in records),
            "avg_total_ms": average(r.get("total_latency_ms") for r in records),
            "n": len(records),
        },
    }
    stats = build_statistics(records)

    successes = [r for r in records if r.get("success")]
    failures = [r for r in records if not r.get("success")]
    record_headers = list(records[0].keys()) if records else [
        "id", "question", "success", "failure_category", "failure_reason"
    ]

    payload = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": mode,
            "dataset": str(dataset_path),
            "n_samples": len(records),
            "framework": "evaluation/P18",
            "frozen_baseline": True,
        },
        "statistics": stats,
        "aggregates": aggregates,
        "records": records,
        "failure_categories": list(FAILURE_CATEGORIES),
    }

    # Required artifact names (also mode-suffixed copies under out_dir)
    write_json(out_dir / "baseline_report.json", payload)
    write_baseline_markdown(
        out_dir / "baseline_summary.md",
        mode=mode,
        stats=stats,
        records=records,
        aggregates=aggregates,
    )
    write_stats_csv(out_dir / "baseline_statistics.csv", stats)
    write_csv(out_dir / "baseline_failures.csv", failures, empty_headers=record_headers)
    write_csv(out_dir / "baseline_success.csv", successes, empty_headers=record_headers)

    # HTML visual
    html_payload = {
        "meta": payload["meta"],
        "aggregates": {
            **aggregates,
            "baseline_stats": {k: v for k, v in stats.items() if not isinstance(v, (list, dict))},
            "failures": stats.get("failure_category_counts") or {},
        },
        "per_sample": [
            {
                "id": r["id"],
                "hybrid_recall@5": r.get("recall@5"),
                "rerank_mrr_after": r.get("mrr_after_ce"),
                "llm_context_coverage": r.get("llm_context_coverage"),
                "error": r.get("failure_category") or r.get("error") or "",
            }
            for r in records
        ],
    }
    write_html(out_dir / "baseline_dashboard.html", html_payload)

    payload["output_dir"] = str(out_dir)
    return payload


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="P18 baseline validation (evaluation only).")
    p.add_argument("--dataset", type=Path, default=None)
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--ids", nargs="*", default=None)
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    report = run_baseline(
        dataset_path=args.dataset,
        out_dir=args.out,
        offline=args.offline,
        limit=args.limit,
        ids=args.ids,
    )
    stats = report["statistics"]
    print(
        f"Baseline [{report['meta']['mode']}] n={stats['n']} "
        f"success={stats['n_success']} ({_pct(stats['success_rate'])}) "
        f"R@5={_fmt(stats.get('avg_hybrid_recall@5'))} "
        f"CEΔ={_fmt(stats.get('avg_ce_improvement'))}"
    )
    print(f"Outputs: {report['output_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
