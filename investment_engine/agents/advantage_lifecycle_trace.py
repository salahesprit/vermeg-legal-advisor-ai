"""Trace du cycle de vie des avantages (observation seule — aucun filtrage).

Activation :
  ADV_LIFECYCLE_TRACE=1
  ou RAG_DEBUG=1

Sortie : stderr (visible même si stdout est capturé par _quiet_pipeline).
"""

from __future__ import annotations

import os
import sys
from typing import Any, Iterable, List, Optional, Sequence


def adv_lifecycle_enabled(verbose: bool = False) -> bool:
    if verbose:
        return True
    for key in ("ADV_LIFECYCLE_TRACE", "RAG_DEBUG"):
        env = (os.environ.get(key) or "").strip().lower()
        if env in ("1", "true", "yes", "on"):
            return True
    return False


def _emit(line: str = "") -> None:
    if not adv_lifecycle_enabled():
        return
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


def _clip(text: Any, n: int = 160) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= n:
        return s
    return s[: n - 1] + "…"


def _sources_of(obj: Any) -> List[str]:
    if obj is None:
        return []
    if isinstance(obj, dict):
        return [str(s) for s in (obj.get("sources") or []) if s][:3]
    return [str(s) for s in (getattr(obj, "sources", None) or []) if s][:3]


def _label_of(obj: Any) -> str:
    if obj is None:
        return ""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        return str(obj.get("label") or obj.get("text") or obj.get("advantage_label") or "")
    return str(
        getattr(obj, "label", None)
        or getattr(obj, "text", None)
        or getattr(obj, "advantage_label", None)
        or ""
    )


def _score_of(obj: Any) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        for k in ("score", "legal_relevance_score", "question_score", "rerank_score"):
            if obj.get(k) is not None:
                return obj.get(k)
        return None
    for attr in ("legal_relevance_score", "score", "question_score"):
        val = getattr(obj, attr, None)
        if val is not None:
            return val
    return None


def _article_of(obj: Any, fallback: str = "") -> str:
    srcs = _sources_of(obj)
    if srcs:
        return " ; ".join(srcs)
    return fallback or "(aucune source)"


def stage(name: str, *, count: Optional[int] = None, extra: str = "") -> None:
    if not adv_lifecycle_enabled():
        return
    header = f"\n===== ADV-LIFECYCLE :: {name}"
    if count is not None:
        header += f" | count={count}"
    if extra:
        header += f" | {extra}"
    header += " ====="
    _emit(header)


def item(kind: str, content: Any, *, score: Any = None, article: str = "") -> None:
    if not adv_lifecycle_enabled():
        return
    sc = score if score is not None else _score_of(content)
    art = article or _article_of(content)
    _emit(f"  [{kind}] {_clip(_label_of(content) or content)}")
    if sc is not None:
        _emit(f"         score={sc}")
    if art:
        _emit(f"         article={_clip(art, 120)}")


def removed(
    *,
    fonction: str,
    raison: str,
    content: Any = None,
    score: Any = None,
    article: str = "",
) -> None:
    """Format imposé pour toute suppression d'avantage."""
    if not adv_lifecycle_enabled():
        return
    _emit("  SUPPRIMÉ")
    _emit(f"  fonction : {fonction}")
    _emit(f"  raison : {raison}")
    sc = score if score is not None else _score_of(content)
    _emit(f"  score : {sc if sc is not None else 'n/a'}")
    _emit(f"  article concerné : {_clip(article or _article_of(content), 140)}")
    label = _label_of(content)
    if label:
        _emit(f"  contenu : {_clip(label)}")


def log_chunks(articles: Sequence[dict], *, domain: str = "") -> None:
    stage("1.chunks_RAG", count=len(articles or []), extra=f"domain={domain or '?'}")
    if not adv_lifecycle_enabled():
        return
    if not articles:
        _emit("  (aucun chunk)")
        return
    for i, art in enumerate(articles[:12], 1):
        label = (
            art.get("article_label")
            or art.get("article")
            or art.get("number")
            or "?"
        )
        year = art.get("fiscal_year") or art.get("year") or ""
        coll = art.get("collection") or art.get("_collection") or ""
        theme = _clip(art.get("theme") or "", 80)
        preview = _clip(
            art.get("chunk_text") or art.get("full_article_text") or "",
            140,
        )
        rerank = art.get("rerank_score")
        _emit(
            f"  [{i}] {label} year={year} coll={coll} "
            f"rerank={rerank} theme={theme}"
        )
        if preview:
            _emit(f"       preview={preview}")


def log_parse_result(
    raw: str,
    result: Any,
    *,
    domain: str = "",
    forced_category: Any = None,
) -> None:
    if not adv_lifecycle_enabled():
        return
    forced = getattr(forced_category, "value", forced_category)
    if result is None:
        removed(
            fonction="parse_legal_fact",
            raison=f"retour None (domain={domain}, forced={forced})",
            content=raw,
            score=None,
            article="",
        )
        return
    ft = getattr(result, "fact_type", None) or ""
    if forced in ("advantage", None, "") or forced is None:
        if ft != "advantage" and (forced == "advantage" or "avantage" in (raw or "").casefold()[:40]):
            removed(
                fonction="parse_legal_fact",
                raison=f"classé {ft!r} au lieu de advantage (domain={domain})",
                content=result,
                score=getattr(result, "score", None),
                article=_article_of(result),
            )


def log_rich_extraction(rich: Optional[dict], *, domain: str = "") -> None:
    rich = rich or {}
    keys = (
        "fiscal_advantages",
        "customs_advantages",
        "financial_advantages",
        "advantages",
        "financial_incentives",
        "financial_aids",
        "tax_benefits",
    )
    bullets: List[str] = []
    for k in keys:
        for b in rich.get(k) or []:
            if b:
                bullets.append(f"{k}: {b}")
    stage(
        "3.rich_extraction[advantages]",
        count=len(bullets),
        extra=f"domain={domain or '?'}",
    )
    if not adv_lifecycle_enabled():
        return
    if not bullets:
        _emit("  (aucune entrée avantage dans rich_extraction)")
        return
    for b in bullets[:20]:
        item("RICH", b)


def log_structured_advantages(rich: Optional[dict], *, domain: str = "") -> None:
    rich = rich or {}
    structured = rich.get("_structured_advantages") or []
    stage(
        "4.rich_extraction[_structured_advantages]",
        count=len(structured) if isinstance(structured, list) else 0,
        extra=f"domain={domain or '?'}",
    )
    if not adv_lifecycle_enabled():
        return
    if not isinstance(structured, list) or not structured:
        _emit("  (absent / vide — merge retombera sur les bullets string)")
        return
    for s in structured[:20]:
        item("STRUCT", s)


def log_entries(
    name: str,
    entries: Iterable[Any],
    *,
    extra: str = "",
) -> None:
    entries_list = [e for e in (entries or []) if e]
    stage(name, count=len(entries_list), extra=extra)
    if not adv_lifecycle_enabled():
        return
    if not entries_list:
        _emit("  (aucun)")
        return
    for e in entries_list[:20]:
        item("KEEP", e)


def explain_relevance_rejection(entry: Any, *, strict: bool = False) -> Optional[str]:
    """Retourne la raison de rejet si is_legally_relevant_fact serait False."""
    from investment_engine.agents.fact_fusion import (
        MIN_LEGAL_RELEVANCE_SCORE,
        MIN_PRESENTABLE_SCORE,
        LegalSpecificity,
        classify_legal_specificity,
        compute_legal_relevance_score,
        is_generic_fact,
    )

    if not entry or not getattr(entry, "text", None):
        return "entrée vide"
    if getattr(entry, "fact_type", None) == "other":
        return "fact_type=other"
    if getattr(entry, "fact_type", None) in ("description", "definition"):
        return f"fact_type={entry.fact_type}"
    if is_generic_fact(entry):
        return "is_generic_fact=True"
    threshold = MIN_LEGAL_RELEVANCE_SCORE if strict else MIN_PRESENTABLE_SCORE
    relevance = getattr(entry, "legal_relevance_score", None) or compute_legal_relevance_score(entry)
    ft = getattr(entry, "fact_type", None)
    if ft in ("advantage", "beneficiary"):
        specificity = getattr(entry, "legal_specificity", None) or classify_legal_specificity(entry)
        if specificity == LegalSpecificity.LOW:
            if strict:
                return f"specificity=LOW + strict (relevance={relevance:.3f})"
            if relevance < threshold:
                return f"specificity=LOW + relevance={relevance:.3f}<{threshold}"
            return None
        if specificity in (LegalSpecificity.HIGH, LegalSpecificity.MEDIUM):
            return None
        if relevance < threshold:
            return f"relevance={relevance:.3f}<{threshold}"
        return None
    if relevance < threshold:
        return f"relevance={relevance:.3f}<{threshold}"
    return None


def explain_presentable_rejection(entry: Any) -> Optional[str]:
    from investment_engine.agents.fact_fusion import (
        MIN_LEGAL_RELEVANCE_SCORE,
        MIN_PRESENTABLE_SCORE,
        LegalSpecificity,
        classify_legal_specificity,
        compute_legal_relevance_score,
        is_generic_fact,
    )

    if not entry or not getattr(entry, "text", None):
        return "entrée vide"
    if getattr(entry, "fact_type", None) == "other":
        return "fact_type=other"
    if getattr(entry, "fact_type", None) in ("description", "definition"):
        return f"fact_type={entry.fact_type}"
    if is_generic_fact(entry):
        return "is_generic_fact=True"
    relevance = getattr(entry, "legal_relevance_score", None) or compute_legal_relevance_score(entry)
    ft = getattr(entry, "fact_type", None)
    if ft in ("advantage", "beneficiary"):
        specificity = getattr(entry, "legal_specificity", None) or classify_legal_specificity(entry)
        if specificity == LegalSpecificity.LOW:
            return "specificity=LOW (non présentable)"
        if specificity in (LegalSpecificity.HIGH, LegalSpecificity.MEDIUM):
            return None
        if relevance < MIN_LEGAL_RELEVANCE_SCORE:
            return f"relevance={relevance:.3f}<{MIN_LEGAL_RELEVANCE_SCORE}"
        if not getattr(entry, "question_match", False) and relevance < 0.50:
            return f"question_match=False + relevance={relevance:.3f}<0.50"
        return None
    if relevance < MIN_PRESENTABLE_SCORE:
        return f"relevance={relevance:.3f}<{MIN_PRESENTABLE_SCORE}"
    return None


def log_filter_diff(
    *,
    fonction: str,
    before: Sequence[Any],
    after: Sequence[Any],
    reason_fn=None,
) -> None:
    """Compare listes avant/après et journalise les suppressions."""
    if not adv_lifecycle_enabled():
        return
    after_ids = {id(x) for x in (after or [])}
    after_labels = {_clip(_label_of(x), 80).casefold() for x in (after or [])}
    for entry in before or []:
        if id(entry) in after_ids:
            continue
        label_key = _clip(_label_of(entry), 80).casefold()
        if label_key and label_key in after_labels:
            continue
        raison = "écarté par filtre"
        if reason_fn is not None:
            try:
                explained = reason_fn(entry)
                if explained:
                    raison = explained
            except Exception as exc:  # noqa: BLE001 — trace only
                raison = f"écarté (explain failed: {exc})"
        removed(
            fonction=fonction,
            raison=raison,
            content=entry,
        )


def log_renderer(kg: Any) -> None:
    if not adv_lifecycle_enabled():
        return
    lr = getattr(kg, "legal_reasoning", None)
    report = getattr(lr, "legal_report", None) if lr else None
    if report is not None:
        app = list(getattr(report, "applicable_advantages", None) or [])
        res = list(getattr(report, "reserved_advantages", None) or [])
        cond = list(getattr(report, "conditional_advantages", None) or [])
        non = list(getattr(report, "non_applicable_advantages", None) or [])
        stage(
            "8.renderer_LegalReport",
            count=len(app) + len(res) + len(cond),
            extra=(
                f"applicable={len(app)} reserved={len(res)} "
                f"conditional={len(cond)} non_applicable={len(non)}"
            ),
        )
        for bucket, name in (
            (app, "APPLICABLE"),
            (res, "SOUS_RESERVE"),
            (cond, "CONDITIONNEL"),
            (non, "NON_APPLICABLE"),
        ):
            for a in bucket[:10]:
                item(name, a)
        if not (app or res or cond):
            _emit("  ⚠ aucun avantage rendu (applicable/sous réserve/conditionnel vides)")
            conclusion = " ".join(getattr(report, "conclusion", None) or [])
            if conclusion:
                _emit(f"  conclusion={_clip(conclusion, 200)}")
        return

    # Chemin legacy
    presentable = []
    for view in getattr(kg, "domain_views", None) or []:
        presentable.extend(getattr(view, "advantages", None) or [])
    presentable.extend(getattr(kg, "merged_advantages", None) or [])
    stage("8.renderer_legacy", count=len(presentable))
    for a in presentable[:15]:
        item("VIEW", a)


__all__ = [
    "adv_lifecycle_enabled",
    "explain_presentable_rejection",
    "explain_relevance_rejection",
    "item",
    "log_chunks",
    "log_entries",
    "log_filter_diff",
    "log_parse_result",
    "log_renderer",
    "log_rich_extraction",
    "log_structured_advantages",
    "removed",
    "stage",
]
