"""Contexte structuré à 3 parties + résumé investissement pour le LLM."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Pattern, Tuple

from investment_engine.geo_brief import GeographicBrief, format_geographic_context_block
from investment_engine.llm_context import (
    build_legal_documents_context,
    format_chunk_display_label,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


# Patterns explicables pour le résumé investissement
_TOPIC_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "avantages_financiers": (
        r"avantage",
        r"incitation",
        r"prime",
        r"bonus",
    ),
    "aides": (
        r"\baide(s)?\b",
        r"accompagnement",
        r"soutien",
    ),
    "subventions": (
        r"subvention",
        r"dotation",
    ),
    "credits": (
        r"credit",
        r"pr[eê]t",
        r"financement",
        r"banque",
    ),
    "exonerations": (
        r"exon[eé]ration",
        r"franchise",
        r"abattement",
        r"d[eé]duction",
    ),
    "risques": (
        r"sanction",
        r"p[eé]nalit",
        r"interdiction",
        r"retrait",
        r"annulation",
        r"limitation",
        r"plafond",
        r"condition",
    ),
}

_COMPILED: Dict[str, List[Pattern]] = {
    key: [re.compile(p, re.IGNORECASE) for p in patterns]
    for key, patterns in _TOPIC_PATTERNS.items()
}

_TOPIC_LABELS = {
    "avantages_financiers": "Avantages financiers",
    "aides": "Aides",
    "subventions": "Subventions",
    "credits": "Crédits / financements",
    "exonerations": "Exonérations",
    "risques": "Risques / conditions restrictives",
}


@dataclass
class InvestmentSummary:
    """Résumé automatique extrait des articles juridiques utiles."""

    avantages_financiers: List[str] = field(default_factory=list)
    aides: List[str] = field(default_factory=list)
    subventions: List[str] = field(default_factory=list)
    credits: List[str] = field(default_factory=list)
    exonerations: List[str] = field(default_factory=list)
    risques: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, List[str]]:
        return {
            "avantages_financiers": list(self.avantages_financiers),
            "aides": list(self.aides),
            "subventions": list(self.subventions),
            "credits": list(self.credits),
            "exonerations": list(self.exonerations),
            "risques": list(self.risques),
        }


def _snippet(text: str, match_start: int, radius: int = 90) -> str:
    start = max(0, match_start - 20)
    end = min(len(text), match_start + radius)
    snippet = text[start:end].strip().replace("\n", " ")
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet = snippet + "…"
    return snippet


def build_investment_summary(articles: List[Dict[str, Any]], max_per_topic: int = 4) -> InvestmentSummary:
    """Parcourt les articles fusionnés et classe les passages utiles."""
    buckets: Dict[str, List[str]] = {k: [] for k in _TOPIC_PATTERNS}
    seen: Dict[str, set] = {k: set() for k in _TOPIC_PATTERNS}

    for article in articles:
        label = format_chunk_display_label(article)
        text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        if not text:
            continue
        for topic, patterns in _COMPILED.items():
            if len(buckets[topic]) >= max_per_topic:
                continue
            for pattern in patterns:
                for match in pattern.finditer(text):
                    key = _normalize(match.group(0) + text[match.start():match.start() + 40])
                    if key in seen[topic]:
                        continue
                    seen[topic].add(key)
                    buckets[topic].append(f"[{label}] {_snippet(text, match.start())}")
                    if len(buckets[topic]) >= max_per_topic:
                        break
                if len(buckets[topic]) >= max_per_topic:
                    break

    return InvestmentSummary(
        avantages_financiers=buckets["avantages_financiers"],
        aides=buckets["aides"],
        subventions=buckets["subventions"],
        credits=buckets["credits"],
        exonerations=buckets["exonerations"],
        risques=buckets["risques"],
    )


def format_legal_context_block(articles: List[Dict[str, Any]]) -> str:
    docs = build_legal_documents_context(articles) if articles else "(aucun article utile)"
    return (
        "=========================\n"
        "CONTEXTE JURIDIQUE\n"
        "=========================\n"
        "Uniquement les articles retenus après retrieval / reranking / fusion.\n\n"
        f"{docs}"
    )


def format_investment_context_block(summary: InvestmentSummary) -> str:
    lines = [
        "=========================",
        "CONTEXTE INVESTISSEMENT",
        "=========================",
        "Résumé automatique à partir des textes juridiques retenus :",
        "",
    ]
    mapping = [
        ("Avantages financiers", summary.avantages_financiers),
        ("Aides", summary.aides),
        ("Subventions", summary.subventions),
        ("Crédits / financements", summary.credits),
        ("Exonérations", summary.exonerations),
        ("Risques", summary.risques),
    ]
    for title, items in mapping:
        lines.append(f"{title} :")
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("- (non identifié dans les extraits retenus)")
        lines.append("")
    return "\n".join(lines).rstrip()


def build_structured_investment_context(
    brief: GeographicBrief,
    articles: List[Dict[str, Any]],
    summary: InvestmentSummary | None = None,
) -> str:
    """Assemble le rapport à 3 parties envoyé au LLM."""
    summary = summary or build_investment_summary(articles)
    return "\n\n".join(
        [
            format_geographic_context_block(brief),
            format_legal_context_block(articles),
            format_investment_context_block(summary),
        ]
    )
