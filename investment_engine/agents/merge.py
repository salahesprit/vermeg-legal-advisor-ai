"""Fusion Agent — assemble les AgentResult en MergedResult (sans SLM, sans recherche)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from investment_engine.agents.base import AgentResult, LegalFactEntry, MergedResult
from investment_engine.agents.fact_merge import merge_cross_domain_advantages
from investment_engine.compact_report import LegalFacts
from investment_engine.domain_detection import DOMAIN_ORDER, LegalDomain


def _dedupe(items: List[str]) -> List[str]:
    seen: set = set()
    out: List[str] = []
    for item in items:
        key = re.sub(r"\s+", " ", (item or "").strip().casefold())
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item.strip())
    return out


def _bullets_from_result(result: AgentResult, keys: Tuple[str, ...]) -> List[str]:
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
    return _dedupe(items)


def _merge_legal_facts(results: List[AgentResult]) -> LegalFacts:
    """Union des faits structurés — premier domaine en tête pour les listes."""
    merged = LegalFacts()
    field_names = [
        "advantages",
        "conditions",
        "limits",
        "procedures",
        "financial_aids",
        "tax_benefits",
        "renewable_energy",
        "withdrawal_conditions",
        "withdrawal_effects",
        "exceptions",
        "deadlines",
        "required_documents",
        "sanctions",
        "beneficiaries",
        "missing_information",
        "sources",
    ]
    for name in field_names:
        bucket: List[str] = []
        for result in results:
            bucket.extend(getattr(result.facts, name, None) or [])
        setattr(merged, name, _dedupe(bucket))
    return merged


def _dedupe_articles(results: List[AgentResult]) -> List[Dict[str, Any]]:
    articles: List[Dict[str, Any]] = []
    seen: set = set()
    for result in results:
        for art in result.articles or []:
            key = (
                art.get("point_id")
                or art.get("article_key")
                or (
                    str(art.get("article_label") or ""),
                    str(art.get("_collection") or art.get("collection") or ""),
                    (art.get("chunk_text") or "")[:80],
                )
            )
            if key in seen:
                continue
            seen.add(key)
            articles.append(art)
    return articles


def _detect_prime_conflicts(results: List[AgentResult]) -> List[str]:
    """Signale deux primes différentes selon les corpus consultés."""
    notes: List[str] = []
    by_domain: Dict[str, List[Tuple[str, str]]] = {}
    for result in results:
        candidates = _bullets_from_result(
            result,
            ("advantages", "financial_aids", "financial_incentives", "fiscal_advantages"),
        )
        for item in candidates:
            if not re.search(r"prime", item, re.I):
                continue
            match = re.search(r"(\d+)\s*%", item)
            if match:
                by_domain.setdefault(result.domain, []).append((match.group(1), item))

    if len(by_domain) < 2:
        return notes

    all_pcts: set = set()
    for pairs in by_domain.values():
        all_pcts |= {pct for pct, _ in pairs}
    if len(all_pcts) <= 1:
        return notes

    labels = {
        "finance": "Loi de finances",
        "investment": "Loi sur l'investissement",
        "exchange": "Code des changes",
    }
    parts = []
    for domain, pairs in by_domain.items():
        label = labels.get(domain, domain)
        detail = pairs[0][1] if pairs else ""
        parts.append(f"{label} : {detail}")
    notes.append(
        "Les textes consultés mentionnent des dispositifs distincts — "
        + " ; ".join(parts)
        + ". Les avantages ne relèvent pas nécessairement du même régime juridique."
    )
    return notes


def _build_sections(results: List[AgentResult]) -> Dict[str, List[str]]:
    finance = next((r for r in results if r.domain == "finance"), None)
    investment = next((r for r in results if r.domain == "investment"), None)
    exchange = next((r for r in results if r.domain == "exchange"), None)

    sections: Dict[str, List[str]] = {}
    if finance:
        fiscal = _bullets_from_result(
            finance,
            ("fiscal_advantages", "tax_benefits", "advantages", "financial_advantages"),
        )
        if fiscal:
            sections["fiscal_advantages"] = fiscal[:6]
    if investment:
        invest = _bullets_from_result(
            investment,
            ("financial_incentives", "financial_aids", "advantages"),
        )
        if invest:
            sections["investment_incentives"] = invest[:6]
    if exchange:
        exch = _bullets_from_result(
            exchange,
            ("advantages", "export_rules", "foreign_currency", "restrictions"),
        )
        if exch:
            sections["exchange_regime"] = exch[:6]

    conditions: List[str] = []
    for result in results:
        conditions.extend(
            _bullets_from_result(result, ("conditions", "eligibility", "withdrawal_conditions"))
        )
    conditions = _dedupe(conditions)
    if conditions:
        sections["conditions"] = conditions[:8]
    return sections


def merge_agent_results(
    results: List[AgentResult],
    question: str = "",
) -> MergedResult:
    """Fusionne les sorties agents en un MergedResult unique (pas de SLM)."""
    ordered = sorted(
        results or [],
        key=lambda r: DOMAIN_ORDER.index(r.domain) if r.domain in DOMAIN_ORDER else 99,
    )
    domains: List[LegalDomain] = [r.domain for r in ordered]
    collections: List[str] = []
    for result in ordered:
        for coll in result.collections_queried or []:
            if coll and coll not in collections:
                collections.append(coll)

    sources: List[str] = []
    for result in ordered:
        sources.extend(result.sources or [])
        sources.extend(result.facts.sources or [])

    return MergedResult(
        question=question,
        domains=domains,
        agent_results=ordered,
        articles=_dedupe_articles(ordered),
        facts=_merge_legal_facts(ordered),
        sources=_dedupe(sources),
        collections_queried=collections,
        sections=_build_sections(ordered),
        merged_advantages=merge_cross_domain_advantages(ordered, question),
        conflicts=_detect_prime_conflicts(ordered),
        has_exploitable_content=any(r.has_exploitable_content for r in ordered),
    )
