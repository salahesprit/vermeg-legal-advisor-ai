"""Deterministic LLM / context evaluation (no GPT)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence, Set

from evaluation.ids import article_id_from_payload, article_ids_from_payloads, gold_id_set, ids_match
from evaluation.metrics import average
from evaluation.pipeline_probe import ProbeResult


_CITATION_RE = re.compile(
    r"\b(?:art(?:icle)?\.?\s*)([0-9]+(?:\s*(?:bis|ter|quater))?)\b",
    re.I,
)
_YEAR_CITATION_RE = re.compile(
    r"\b(20[0-9]{2})\b.{0,40}?\b(?:art(?:icle)?\.?\s*)([0-9]+(?:\s*(?:bis|ter|quater))?)\b",
    re.I,
)


def _context_blob(articles: Sequence[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for a in articles:
        parts.append(
            " ".join(
                str(a.get(k) or "")
                for k in (
                    "theme",
                    "chunk_text",
                    "full_article_text",
                    "article_label",
                    "title",
                )
            )
        )
    return "\n".join(parts)


def _citations_in_text(text: str) -> Set[str]:
    found: Set[str] = set()
    for m in _YEAR_CITATION_RE.finditer(text or ""):
        found.add(f"{m.group(1)}-{m.group(2).replace(' ', '')}")
    for m in _CITATION_RE.finditer(text or ""):
        found.add(f"art_{m.group(1).replace(' ', '_')}")
    return found


def evaluate_llm(probe: ProbeResult, sample: Dict[str, Any]) -> Dict[str, Any]:
    gold = gold_id_set(sample.get("expected_articles") or [])
    articles = probe.llm_articles or []
    ctx_ids = article_ids_from_payloads(articles)
    ctx_blob = _context_blob(articles)
    answer = probe.llm_answer or ""

    expected_used = any(ids_match(i, gold) for i in ctx_ids)
    # Context coverage: fraction of gold ids present in prepared context
    if gold:
        covered = sum(1 for g in gold if any(ids_match(p, {g}) for p in ctx_ids))
        context_coverage = covered / len(gold)
    else:
        context_coverage = 0.0

    citations = _citations_in_text(answer) if answer else set()
    citation_hits = sum(1 for c in citations if ids_match(c, set(ctx_ids) | gold))
    citation_coverage = (citation_hits / len(citations)) if citations else None

    # Hallucination: citations in answer that match neither context nor gold
    hallucinated = []
    if answer:
        for c in citations:
            if not ids_match(c, set(ctx_ids)) and not ids_match(c, gold):
                hallucinated.append(c)

    # Soft lexical coverage of gold article numbers in context text
    lexical_hits = 0
    for g in sample.get("expected_articles") or []:
        token = str(g).split("-")[-1]
        if token and re.search(rf"\b{re.escape(token)}\b", ctx_blob):
            lexical_hits += 1
    lexical_coverage = (
        lexical_hits / len(sample["expected_articles"])
        if sample.get("expected_articles")
        else 0.0
    )

    return {
        "sample_id": probe.sample_id,
        "n_llm_articles": len(articles),
        "context_article_ids": ctx_ids[:20],
        "expected_article_used": bool(expected_used),
        "context_coverage": context_coverage,
        "lexical_coverage": lexical_coverage,
        "answer_length": len(answer),
        "answer_present": bool(answer.strip()),
        "citation_coverage": citation_coverage,
        "n_citations": len(citations),
        "hallucinated_citations": hallucinated,
        "hallucination_flag": bool(hallucinated),
        "llm_latency_ms": probe.timings.llm_prepare_ms,
        "error": probe.error,
    }


def aggregate_llm(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows) or 1
    return {
        "n": len(rows),
        "expected_article_used_rate": average(
            1.0 if r.get("expected_article_used") else 0.0 for r in rows
        ),
        "avg_context_coverage": average(r.get("context_coverage") for r in rows),
        "avg_lexical_coverage": average(r.get("lexical_coverage") for r in rows),
        "avg_answer_length": average(r.get("answer_length") for r in rows),
        "hallucination_rate": average(
            1.0 if r.get("hallucination_flag") else 0.0 for r in rows
        ),
        "avg_citation_coverage": average(r.get("citation_coverage") for r in rows),
        "avg_llm_latency_ms": average(r.get("llm_latency_ms") for r in rows),
        "answer_present_rate": sum(1 for r in rows if r.get("answer_present")) / n,
    }
