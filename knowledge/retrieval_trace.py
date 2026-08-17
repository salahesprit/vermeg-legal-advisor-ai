"""Trace complet du pipeline retrieval RAG (observation uniquement, sans changer la logique)."""

from __future__ import annotations

import contextlib
import io
import re
from typing import Any, Dict, List, Optional, Sequence, Set

DEFAULT_TRACE_LIMIT = 15


def _normalize_text(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def article_token(item: Dict[str, Any]) -> Optional[str]:
    label = str(item.get("article_label") or item.get("article") or "")
    m = re.search(
        r"\b(?:art|article)\.?\s*([0-9]+(?:\s*(?:bis|ter|quater))?|premier)\b",
        _normalize_text(label),
    )
    if m:
        return f"art_{m.group(1).replace(' ', '_')}"
    if item.get("article_number") is not None:
        return f"art_{item['article_number']}"
    return None


def normalize_article_token(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, int):
        return f"art_{value}"
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("art_"):
        return text.lower()
    return article_token({"article_label": text})


def build_rerank_passage(item: Dict[str, Any]) -> str:
    passage_parts = [
        item.get("title") or "",
        item.get("number") or "",
        item.get("theme") or "",
        item.get("article_label") or item.get("article") or "",
        item.get("chunk_text") or "",
    ]
    return " | ".join(part for part in passage_parts if part)


def snapshot_articles(
    items: Sequence[Dict[str, Any]],
    *,
    limit: int = DEFAULT_TRACE_LIMIT,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for rank, item in enumerate(list(items)[:limit], 1):
        rows.append(
            {
                "rank": rank,
                "token": article_token(item),
                "article_label": item.get("article_label") or item.get("article"),
                "collection": item.get("collection") or item.get("_collection"),
                "law_number": item.get("law_number"),
                "dense_score": item.get("dense_score"),
                "bm25_score": item.get("bm25_score"),
                "rrf_score": item.get("rrf_score"),
                "rerank_score": item.get("rerank_score"),
                "theme": (item.get("theme") or "")[:120] or None,
            }
        )
    return rows


def append_trace_stage(
    stages: List[Dict[str, Any]],
    name: str,
    items: Sequence[Dict[str, Any]],
    *,
    limit: int = DEFAULT_TRACE_LIMIT,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    stage: Dict[str, Any] = {
        "stage": name,
        "count": len(items),
        "articles": snapshot_articles(items, limit=limit),
    }
    if extra:
        stage.update(extra)
    stages.append(stage)


def _gold_tokens(gold_articles: Optional[Sequence[Any]]) -> Set[str]:
    tokens: Set[str] = set()
    if not gold_articles:
        return tokens
    for entry in gold_articles:
        if isinstance(entry, int):
            tokens.add(f"art_{entry}")
            continue
        tok = normalize_article_token(entry)
        if tok:
            tokens.add(tok)
    return tokens


def _stage_gold_hits(stage: Dict[str, Any], gold: Set[str]) -> List[str]:
    if not gold:
        return []
    found: List[str] = []
    for row in stage.get("articles") or []:
        tok = row.get("token")
        if tok and tok in gold and tok not in found:
            found.append(tok)
    return found


def run_retrieval_trace(
    question: str,
    *,
    years: Optional[List[int]] = None,
    limit: int = DEFAULT_TRACE_LIMIT,
    gold_articles: Optional[Sequence[Any]] = None,
    focus_article: Optional[Any] = None,
) -> Dict[str, Any]:
    """Debug / Test: stage-by-stage Hybrid trace without RetrievalPlan.

    Calls ``hybrid_search(question)`` without ``_retrieval_plan_authoritative``.
    Not a production Control Plane entry (P16).
    """
    from Query_assistant import LegalAssistantEngine, detect_intent, group_by_article
    from investment_engine.llm_context import (
        LLM_MAX_ARTICLES,
        LLM_RERANK_MIN_SCORE,
        balance_tre_general_articles,
        merge_article_chunks,
        select_chunks_for_llm,
    )
    from rag_context import apply_type_limits, detect_question_type, filter_articles_by_relevance

    from knowledge.retrieval_scoring import rerank_query_from_context

    engine = LegalAssistantEngine.get()
    intent: Dict[str, Any] = detect_intent(question)
    intent["_defer_rerank_threshold"] = True
    intent["_trace_retrieval"] = True
    intent.setdefault("_trace_stages", [])

    if years:
        intent["years"] = years
        intent["is_comparison"] = intent.get("is_comparison") or len(years) >= 2
        intent["question_type"] = detect_question_type(question, intent)

    with contextlib.redirect_stdout(io.StringIO()):
        payloads = engine.hybrid_search(question, intent)

    stages: List[Dict[str, Any]] = list(intent.get("_trace_stages") or [])
    append_trace_stage(stages, "hybrid_search_return", payloads, limit=limit)

    # --- Chemin investment_assistant (prepare_articles_for_llm, étape par étape) ---
    min_score = LLM_RERANK_MIN_SCORE
    if intent.get("is_exchange"):
        from investment_engine.llm_context import LLM_EXCHANGE_RERANK_MIN_SCORE

        min_score = LLM_EXCHANGE_RERANK_MIN_SCORE
        dbg = intent.get("_debug") or {}
        if dbg.get("multi_query"):
            min_score = LLM_RERANK_MIN_SCORE

    selected = select_chunks_for_llm(payloads, min_score=min_score)
    append_trace_stage(stages, "select_chunks_for_llm", selected, limit=limit)

    if intent.get("is_tre_general"):
        tre_selected = balance_tre_general_articles(
            select_chunks_for_llm(payloads, min_score=LLM_RERANK_MIN_SCORE, max_articles=30)
            or payloads,
        )
        selected = tre_selected
        append_trace_stage(stages, "balance_tre_general_articles", selected, limit=limit)

    if not selected and payloads:
        selected = select_chunks_for_llm(payloads, min_score=LLM_RERANK_MIN_SCORE)
        append_trace_stage(stages, "select_chunks_fallback_min_score", selected, limit=limit)

    if not selected and payloads:
        ranked = sorted(
            payloads,
            key=lambda c: float(c.get("rerank_score") or 0.0),
            reverse=True,
        )
        selected = ranked[:LLM_MAX_ARTICLES]
        append_trace_stage(stages, "select_chunks_fallback_top_k", selected, limit=limit)

    merged = merge_article_chunks(selected)
    append_trace_stage(stages, "merge_article_chunks", merged, limit=limit)

    slm_articles = list(merged)
    if intent.get("is_exchange") and not intent.get("is_tre_general"):
        from knowledge.exchange_topics import filter_merged_articles_by_topic

        slm_articles = filter_merged_articles_by_topic(merged, intent)
        append_trace_stage(stages, "filter_merged_articles_by_topic", slm_articles, limit=limit)

    append_trace_stage(stages, "sent_to_slm", slm_articles, limit=limit)

    # --- Chemin Query_assistant.answer (post-rerank alternatif) ---
    if not intent.get("comparison_retrieval"):
        grouped = group_by_article(payloads)
        append_trace_stage(stages, "group_by_article", grouped, limit=limit)

        filtered = filter_articles_by_relevance(grouped, question, intent)
        append_trace_stage(stages, "filter_articles_by_relevance", filtered, limit=limit)

        limited = apply_type_limits(filtered, intent)
        append_trace_stage(stages, "apply_type_limits", limited, limit=limit)

        from Query_assistant import RERANK_OUTPUT_TOP_K

        qa_final = limited[:RERANK_OUTPUT_TOP_K]
        append_trace_stage(stages, "qa_path_final", qa_final, limit=limit)

    gold = _gold_tokens(gold_articles)
    if gold:
        for stage in stages:
            stage["gold_hits"] = _stage_gold_hits(stage, gold)

    focus_token = normalize_article_token(focus_article)
    focus_trace: Optional[Dict[str, Any]] = None
    if focus_token:
        rerank_query = rerank_query_from_context(question, intent)
        focus_trace = {"focus_token": focus_token, "rerank_query": rerank_query, "matches": []}
        for stage in stages:
            stage_name = str(stage.get("stage") or "")
            for item in stage.get("articles") or []:
                if item.get("token") != focus_token:
                    continue
                source_payload = None
                for payload in payloads:
                    if article_token(payload) == focus_token:
                        source_payload = payload
                        break
                match = dict(item)
                if source_payload is not None:
                    match["rerank_passage"] = build_rerank_passage(source_payload)
                    match["chunk_text_preview"] = (source_payload.get("chunk_text") or "")[:1200]
                    match["theme_full"] = source_payload.get("theme")
                    match["title"] = source_payload.get("title") or source_payload.get("law_title")
                match["stage"] = stage_name
                focus_trace["matches"].append(match)

    dbg = intent.get("_debug") or {}
    return {
        "question": question,
        "years": years,
        "gold_tokens": sorted(gold),
        "collections_queried": list(dbg.get("collections_queried") or []),
        "retrieved_count": dbg.get("retrieved_count"),
        "filtered_count": dbg.get("filtered_count"),
        "reranked_count": dbg.get("reranked_count"),
        "stages": stages,
        "hybrid_search_payloads": payloads,
        "slm_articles": slm_articles,
        "sent_to_slm_count": len(slm_articles),
        "focus_trace": focus_trace,
    }


def format_trace_report(trace: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append(f"Question: {trace.get('question')}")
    if trace.get("gold_tokens"):
        lines.append(f"Gold: {', '.join(trace['gold_tokens'])}")
    collections = trace.get("collections_queried") or []
    if collections:
        lines.append(f"Collections: {', '.join(collections)}")
    lines.append("")

    for stage in trace.get("stages") or []:
        name = stage.get("stage", "?")
        count = stage.get("count", 0)
        lines.append(f"== {name} ({count}) ==")
        gold_hits = stage.get("gold_hits") or []
        if gold_hits:
            lines.append(f"  gold hits: {', '.join(gold_hits)}")
        articles = stage.get("articles") or []
        if not articles:
            lines.append("  (aucun)")
            continue
        for row in articles:
            label = row.get("article_label") or "-"
            collection = row.get("collection") or "-"
            token = row.get("token") or "-"
            scores = []
            if row.get("dense_score") is not None:
                scores.append(f"dense={row['dense_score']}")
            if row.get("bm25_score") is not None:
                scores.append(f"bm25={row['bm25_score']}")
            if row.get("rrf_score") is not None:
                scores.append(f"rrf={row['rrf_score']}")
            if row.get("rerank_score") is not None:
                scores.append(f"rerank={row['rerank_score']}")
            score_txt = " | ".join(scores) if scores else "-"
            lines.append(
                f"  [{row.get('rank')}] {label} | {token} | {collection} | {score_txt}"
            )
        lines.append("")

    focus = trace.get("focus_trace")
    if focus:
        lines.append(f"== focus_article {focus.get('focus_token')} ==")
        lines.append(f"rerank_query: {focus.get('rerank_query') or '-'}")
        matches = focus.get("matches") or []
        if not matches:
            lines.append("  (aucune occurrence)")
        for match in matches:
            lines.append(
                f"  stage={match.get('stage')} rank={match.get('rank')} "
                f"rerank={match.get('rerank_score')} rrf={match.get('rrf_score')}"
            )
            if match.get("title"):
                lines.append(f"  title: {match['title']}")
            if match.get("theme_full"):
                lines.append(f"  theme: {match['theme_full']}")
            if match.get("rerank_passage"):
                lines.append(f"  passage: {match['rerank_passage']}")
            elif match.get("chunk_text_preview"):
                lines.append(f"  chunk_preview: {match['chunk_text_preview']}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
