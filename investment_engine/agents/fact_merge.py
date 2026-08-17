"""Fusion transversale des faits juridiques (avantages, obligations)."""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Set, Tuple

from investment_engine.agents.base import AgentResult, LegalFactEntry
from investment_engine.agents.fact_quality import (
    filter_exploitable_facts,
    is_exploitable_fact,
    rank_exchange_facts,
    resolve_source_for_text,
)
from investment_engine.agents.fact_classifier import (
    FactType,
    build_fact_entry,
    compress_obligation_summary,
    compute_fact_scores,
    enrich_fact_metadata,
)
from investment_engine.agents.fact_dedupe import merge_fact_entries, filter_sources_for_domain
from investment_engine.agents.fact_fusion import fact_belongs_to_domain
from investment_engine.agents.legal_fact_parser import parse_legal_fact
from investment_engine.domain_detection import DOMAIN_ORDER, LegalDomain

_DOMAIN_SOURCE_LABELS: Dict[LegalDomain, str] = {
    "finance": "la loi de finances",
    "investment": "la loi sur l'investissement",
    "exchange": "le code des changes",
    "company": "le code des sociétés commerciales",
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\s+", " ", text).strip().casefold()
    return text


def _tokens(text: str) -> Set[str]:
    stop = {"de", "du", "des", "la", "le", "les", "un", "une", "et", "ou", "en", "au", "aux", "par", "pour"}
    return {t for t in re.findall(r"[a-z0-9]+", _normalize(text)) if t not in stop and len(t) > 2}


def _similar_facts(a: str, b: str) -> bool:
    na, nb = _normalize(a), _normalize(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    overlap = len(ta & tb) / max(1, min(len(ta), len(tb)))
    return overlap >= 0.55


def similar_fact_texts(a: str, b: str) -> bool:
    return _similar_facts(a, b)


def _bullets_from_result(
    result: AgentResult,
    keys: Tuple[str, ...],
    *,
    question: str = "",
    skip_question_filter: bool = False,
) -> List[str]:
    items: List[str] = []
    rich = result.rich_extraction or {}
    facts = result.facts
    for key in keys:
        bucket = rich.get(key)
        if isinstance(bucket, list):
            items.extend(str(x) for x in bucket if x)
    if facts:
        for key in keys:
            bucket = getattr(facts, key, None)
            if isinstance(bucket, list):
                items.extend(str(x) for x in bucket if x)
    return filter_exploitable_facts(
        items, domain=result.domain, question=question or result.question,
        skip_question_filter=skip_question_filter,
    )


def _dedupe_strings(items: List[str]) -> List[str]:
    seen: set = set()
    out: List[str] = []
    for item in items:
        key = _normalize(item)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item.strip())
    return out


def _advantage_keys(domain: LegalDomain) -> Tuple[str, ...]:
    if domain == "finance":
        return (
            "fiscal_advantages", "customs_advantages", "tax_benefits",
            "advantages", "financial_advantages",
        )
    if domain == "investment":
        return ("financial_incentives", "financial_aids", "advantages")
    return ("advantages", "export_rules", "foreign_currency")


def _obligation_keys(domain: LegalDomain) -> Tuple[str, ...]:
    if domain == "exchange":
        return ("procedures", "required_documents", "restrictions")
    return ("required_documents", "procedures")


def _sources_for_domain(result: AgentResult) -> List[str]:
    sources = list(result.sources or [])
    if not sources and result.facts:
        sources = list(result.facts.sources or [])
    return _dedupe_strings(sources)


def merge_cross_domain_advantages(
    results: List[AgentResult],
    question: str = "",
) -> List[LegalFactEntry]:
    """Regroupe les avantages métier issus de plusieurs corpus."""
    from investment_engine.agents.advantage_lifecycle_trace import (
        adv_lifecycle_enabled,
        log_entries,
        removed,
        stage,
    )

    entries: List[LegalFactEntry] = []
    if adv_lifecycle_enabled():
        stage("5.merge_cross_domain_advantages", extra="début")

    for result in results:
        domain = result.domain
        q = question or result.question
        # Préférer les faits déjà structurés par l'agent (évite re-parse destructeur).
        structured = _structured_advantages_from_result(result, domain)
        if structured:
            if adv_lifecycle_enabled():
                stage(
                    "5.merge_cross_domain_advantages",
                    count=len(structured),
                    extra=f"via _structured_advantages domain={domain}",
                )
            for entry in structured:
                _merge_advantage_entry(entries, entry, domain)
            continue

        # skip_question_filter=True : les avantages déjà extraits par l'agent
        # ne doivent pas être détruits par detect_question_focus (ex. focus
        # « obligations » sur une question « avantages et obligations »).
        bullets = _dedupe_strings(
            _bullets_from_result(
                result, _advantage_keys(domain), question=q, skip_question_filter=True,
            )
        )
        if adv_lifecycle_enabled():
            stage(
                "5.merge_cross_domain_advantages",
                count=len(bullets),
                extra=f"via bullets domain={domain}",
            )
        domain_sources = _sources_for_domain(result)
        conditions = _dedupe_strings(
            _bullets_from_result(
                result, ("conditions", "eligibility"), question=q, skip_question_filter=True,
            )
        )

        for bullet in bullets:
            sources = resolve_source_for_text(
                bullet, result.articles or [], domain_sources, domain=domain,
            )
            entry = build_fact_entry(
                bullet, domain, sources, question=q, conditions=conditions[:3],
            )
            if not entry or entry.fact_type not in (
                FactType.ADVANTAGE.value, FactType.BENEFICIARY.value,
            ):
                if adv_lifecycle_enabled():
                    removed(
                        fonction="merge_cross_domain_advantages",
                        raison=(
                            "build_fact_entry None"
                            if not entry
                            else f"fact_type={entry.fact_type!r} (pas advantage/beneficiary)"
                        ),
                        content=bullet,
                        score=getattr(entry, "score", None) if entry else None,
                        article="; ".join(sources[:2]) if sources else "",
                    )
                continue
            if not fact_belongs_to_domain(entry, domain):
                # Contenu fiscal extrait par l'agent investment (collections LF) :
                # rattacher au domaine sémantique plutôt que jeter.
                from investment_engine.agents.fact_fusion import infer_content_domain

                inferred = infer_content_domain(
                    f"{entry.label} {entry.description} {entry.text}",
                    fact_type=entry.fact_type,
                )
                if inferred and inferred != domain:
                    entry.domains = [inferred]
                    from investment_engine.agents.fact_dedupe import filter_sources_for_domain

                    kept = filter_sources_for_domain(sources or domain_sources, inferred)
                    if kept:
                        entry.sources = kept
                    _merge_advantage_entry(entries, entry, inferred)
                else:
                    if adv_lifecycle_enabled():
                        removed(
                            fonction="merge_cross_domain_advantages.fact_belongs_to_domain",
                            raison=f"contenu hors domaine {domain} (inferred={inferred})",
                            content=entry,
                            article="; ".join((entry.sources or [])[:2]),
                        )
                continue
            _merge_advantage_entry(entries, entry, domain)

    for entry in entries:
        entry.domains.sort(key=lambda d: DOMAIN_ORDER.index(d) if d in DOMAIN_ORDER else 99)
    merged = merge_fact_entries(entries)
    log_entries(
        "5.merge_cross_domain_advantages",
        merged,
        extra="après merge_fact_entries",
    )
    return merged


def _structured_advantages_from_result(
    result: AgentResult,
    domain: LegalDomain,
) -> List[LegalFactEntry]:
    """Rehydrate `_structured_advantages` si l'agent les a déjà parsés."""
    rich = result.rich_extraction or {}
    raw_list = rich.get("_structured_advantages")
    if not isinstance(raw_list, list) or not raw_list:
        return []
    out: List[LegalFactEntry] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or item.get("label") or "").strip()
        if not text:
            continue
        entry = LegalFactEntry(
            text=text,
            domains=list(item.get("domains") or [domain]),
            sources=list(item.get("sources") or []),
            conditions=list(item.get("conditions") or []),
            fact_type=str(item.get("fact_type") or FactType.ADVANTAGE.value),
            category=str(item.get("category") or FactType.ADVANTAGE.value),
            label=str(item.get("label") or ""),
            nature=str(item.get("nature") or ""),
            description=str(item.get("description") or ""),
            beneficiaries=list(item.get("beneficiaries") or []),
            exceptions=list(item.get("exceptions") or []),
            relevance=float(item.get("relevance") or 0.7),
            question_match=bool(item.get("question_match", True)),
            question_score=float(item.get("question_score") or 0.7),
            importance=float(item.get("importance") or 0.7),
            score=float(item.get("score") or 0.7),
        )
        if entry.fact_type not in (FactType.ADVANTAGE.value, FactType.BENEFICIARY.value):
            continue
        # Recalculer les scores pour la question courante
        rebuilt = build_fact_entry(
            entry.label or entry.text,
            domain if domain in (entry.domains or [domain]) else (entry.domains or [domain])[0],
            entry.sources or _sources_for_domain(result),
            question=result.question,
            conditions=entry.conditions,
        )
        if rebuilt:
            if entry.sources and not rebuilt.sources:
                rebuilt.sources = list(entry.sources)
            if entry.beneficiaries and not rebuilt.beneficiaries:
                rebuilt.beneficiaries = list(entry.beneficiaries)
            out.append(enrich_fact_metadata(rebuilt))
        else:
            out.append(enrich_fact_metadata(entry))
    return out


def _merge_advantage_entry(
    entries: List[LegalFactEntry],
    entry: LegalFactEntry,
    domain: LegalDomain,
) -> None:
    if domain not in entry.domains:
        entry.domains.append(domain)
    for existing in entries:
        if _similar_facts(existing.label or existing.text, entry.label or entry.text):
            if domain not in existing.domains:
                existing.domains.append(domain)
            for src in entry.sources or []:
                if src and src not in existing.sources:
                    existing.sources.append(src)
            for cond in entry.conditions or []:
                if cond and cond not in existing.conditions:
                    existing.conditions.append(cond)
            existing.question_score = max(existing.question_score, entry.question_score)
            existing.importance = max(existing.importance, entry.importance)
            existing.score = max(existing.score, entry.score)
            existing.relevance = existing.score
            return
    entries.append(enrich_fact_metadata(entry))


def collect_regulatory_obligations(
    results: List[AgentResult],
    question: str = "",
) -> List[LegalFactEntry]:
    """Obligations réglementaires (priorité code des changes) — faits métier uniquement."""
    obligations: List[LegalFactEntry] = []
    seen: set = set()

    ordered = sorted(
        results,
        key=lambda r: DOMAIN_ORDER.index(r.domain) if r.domain in DOMAIN_ORDER else 99,
    )
    for result in ordered:
        if result.domain != "exchange":
            continue
        q = question or result.question
        bullets = rank_exchange_facts(
            _dedupe_strings(
                _bullets_from_result(
                    result, _obligation_keys("exchange"), question=q, skip_question_filter=True,
                )
            ),
            q,
            skip_question_filter=True,
        )
        fallback = _sources_for_domain(result)
        for bullet in bullets:
            sources = resolve_source_for_text(
                bullet, result.articles or [], fallback, domain="exchange",
            )[:2]
            # Essayer d'abord le texte brut, puis le résumé compressé
            fact = parse_legal_fact(
                bullet, domain="exchange", sources=sources, question=q,
                forced_category=FactType.OBLIGATION,
            )
            if fact is None:
                summary = compress_obligation_summary(bullet)
                fact = parse_legal_fact(
                    summary, domain="exchange", sources=sources, question=q,
                    forced_category=FactType.OBLIGATION,
                )
            if fact is None:
                continue
            if fact.fact_type not in (FactType.OBLIGATION.value, FactType.PROCEDURE.value, FactType.RESTRICTION.value):
                continue
            key = _normalize(fact.label or fact.text)
            if key in seen:
                continue
            seen.add(key)
            q_score, importance, score = compute_fact_scores(
                fact.label or fact.text, FactType.OBLIGATION, question=q, domain="exchange",
            )
            fact.question_score = q_score
            fact.importance = importance
            fact.score = score
            fact.relevance = score
            obligations.append(enrich_fact_metadata(fact))
    return merge_fact_entries(obligations)[:6]


def domain_label_list(domains: List[LegalDomain]) -> str:
    labels = [_DOMAIN_SOURCE_LABELS[d] for d in DOMAIN_ORDER if d in domains]
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " et " + labels[-1]


def domains_phrase(domains: List[LegalDomain]) -> str:
    """Phrase « prévue par la loi de finances et la loi sur l'investissement »."""
    labels = [_DOMAIN_SOURCE_LABELS[d] for d in DOMAIN_ORDER if d in domains]
    if not labels:
        return ""
    if len(labels) == 1:
        return f"(prévue par {labels[0]})"
    return f"(prévue par {' et '.join(labels)})"
