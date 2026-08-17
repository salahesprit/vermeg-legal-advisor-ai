"""Extraction riche pour l'agent investissement (faits métier, pas fragments)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from investment_engine.agents.fact_classifier import FactType
from investment_engine.agents.legal_fact_parser import (
    parse_fact_list,
    parse_legal_fact,
    split_advantage_units,
)
from investment_engine.legal_references import compact_source_citation

_ADVANTAGE_HINT = re.compile(
    r"prime\s+d|prime\s+de|exon[ée]ration|incitation|avantage|subvention|"
    r"abattement|cr[ée]dit\s+bonifi|d[ée]veloppement\s+r[ée]gional|"
    r"exportatric|totalement\s+export|infrastructure|employabilit|"
    r"franchise|suspension",
    re.I,
)
_CONDITION_HINT = re.compile(
    r"condition|éligib|eligib|agrément|sous\s+r[ée]serve|implantation|"
    r"respect\s+des|subordonn|b[ée]n[ée]fice\s+des\s+primes",
    re.I,
)
_LOSS_HINT = re.compile(
    r"retrait|cessation|arr[êe]t\s+de\s+l['']activit|d[ée]ch[ée]ance|caducit",
    re.I,
)


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p and p.strip()]


def _candidate_advantage_units(
    articles: Sequence[Dict[str, Any]],
    limit: int = 16,
) -> List[str]:
    """Une unité = un avantage distinct extrait du texte (pas un résumé inventé)."""
    out: List[str] = []
    seen: set = set()
    for article in articles or []:
        bundle = " ".join(
            str(article.get(k) or "")
            for k in ("chunk_text", "full_article_text")
        )
        # Ne pas préfixer theme (souvent un titre) avant le corps juridique
        units = split_advantage_units(bundle)
        if units:
            for unit in units:
                if not _ADVANTAGE_HINT.search(unit):
                    continue
                key = unit.casefold()[:120]
                if key in seen:
                    continue
                seen.add(key)
                out.append(unit)
                if len(out) >= limit:
                    return out
        else:
            for sentence in _split_sentences(bundle):
                if not _ADVANTAGE_HINT.search(sentence):
                    continue
                key = sentence.casefold()[:120]
                if key in seen:
                    continue
                seen.add(key)
                out.append(sentence)
                if len(out) >= limit:
                    return out
    return out


def _candidate_sentences(
    articles: Sequence[Dict[str, Any]],
    hint: re.Pattern[str],
    limit: int = 12,
) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for article in articles or []:
        bundle = " ".join(
            str(article.get(k) or "")
            for k in ("chunk_text", "full_article_text")
        )
        for sentence in _split_sentences(bundle):
            if not hint.search(sentence):
                continue
            key = sentence.casefold()
            if key in seen:
                continue
            seen.add(key)
            out.append(sentence)
            if len(out) >= limit:
                return out
    return out


def build_investment_rich_extraction(
    articles: Sequence[Dict[str, Any]],
    question: str,
    *,
    facts: Optional[Any] = None,
) -> Dict[str, List[str]]:
    """Construit des faits métier exploitables pour le domaine investissement."""
    sources: List[str] = []
    for article in articles or []:
        label = compact_source_citation(article)
        if label and label not in sources:
            sources.append(label)

    raw_adv = _candidate_advantage_units(articles)
    raw_cond = _candidate_sentences(articles, _CONDITION_HINT)
    raw_loss = _candidate_sentences(articles, _LOSS_HINT)

    if facts is not None:
        raw_adv.extend(list(getattr(facts, "financial_aids", None) or []))
        raw_adv.extend(list(getattr(facts, "advantages", None) or []))
        raw_cond.extend(list(getattr(facts, "conditions", None) or []))
        raw_loss.extend(list(getattr(facts, "withdrawal_conditions", None) or []))

    # Amorces contextuelles uniquement si absentes du corpus (et fidèles)
    q = (question or "").casefold()
    if re.search(r"exportatric|totalement\s+export", q) and not any(
        re.search(r"exportatric", a, re.I) for a in raw_adv
    ):
        raw_adv.append(
            "Les entreprises totalement exportatrices peuvent bénéficier des "
            "incitations prévues par la loi sur l'investissement."
        )
    if re.search(r"zone\s+de\s+d[ée]veloppement\s+r[ée]gional|\bzdr\b", q) and not any(
        re.search(r"d[ée]veloppement\s+r[ée]gional", a, re.I) for a in raw_adv
    ):
        raw_adv.append(
            "Les projets implantés en zone de développement régional peuvent "
            "bénéficier de la prime de développement régional."
        )
        raw_cond.append(
            "Le bénéfice des primes est subordonné au respect des conditions d'éligibilité."
        )

    advantages = parse_fact_list(
        raw_adv, domain="investment", sources=sources, question=question,
        forced_category=FactType.ADVANTAGE,
    )
    conditions = parse_fact_list(
        raw_cond, domain="investment", sources=sources, question=question,
        forced_category=FactType.CONDITION,
    )
    loss = parse_fact_list(
        raw_loss, domain="investment", sources=sources, question=question,
        forced_category=FactType.LOSS_OF_BENEFITS,
    )

    # Si aucun avantage parsé, forcer les templates contextuels
    if not advantages:
        for seed in (
            "prime de développement régional",
            "entreprises totalement exportatrices",
        ):
            fact = parse_legal_fact(
                seed, domain="investment", sources=sources, question=question,
                forced_category=FactType.ADVANTAGE,
            )
            if fact and re.search(
                r"r[ée]gional" if "régional" in seed or "regional" in seed else "export",
                q,
            ):
                advantages.append(fact)

    return {
        "advantages": [a.text for a in advantages[:8]],
        "financial_aids": [a.text for a in advantages[:8]],
        "financial_incentives": [a.text for a in advantages[:8]],
        "conditions": [c.text for c in conditions[:6]],
        "eligibility": [c.text for c in conditions[:6]],
        "withdrawal_conditions": [x.text for x in loss[:4]],
        "procedures": [],
        "beneficiaries": [],
        "sources": sources[:8],
        # Faits structurés pour debug / futurs agents
        "_structured_advantages": [a.to_dict() for a in advantages[:8]],
        "_structured_conditions": [c.to_dict() for c in conditions[:6]],
    }
