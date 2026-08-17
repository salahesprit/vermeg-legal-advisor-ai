"""Retrieval juridique adapté au score géographique."""

from __future__ import annotations

import logging
from typing import List, Optional

from investment_engine.query_extraction import InvestmentExtraction
from investment_engine.geo_brief import GeographicBrief, LOW_GEO_SCORE_THRESHOLD
from knowledge.project_profile_loader import get_project_profile
from knowledge.retrieval_scoring import (
    DEFAULT_RETRIEVAL_BY_TYPE,
    DEFAULT_TAGS_BY_TYPE,
    RetrievalContext,
    _normalize,
    _strip_governorate_from_question,
)

logger = logging.getLogger(__name__)

# Mots-clés ajoutés quand le score géographique est faible
LOW_SCORE_RETRIEVAL_KEYWORDS: List[str] = [
    "implantation",
    "zones prioritaires",
    "incitations régionales",
    "zones de développement régional",
    "développement régional",
    "aides investissement",
    "primes régionales",
    "avantages fiscaux régionaux",
    "investissement régional",
]

LOW_SCORE_RETRIEVAL_TAGS: List[str] = [
    "zone_developpement",
    "developpement_regional",
    "loi_investissement",
    "primes_aides",
    "investissement",
    "incitation",
]


def build_geo_aware_retrieval_context(
    question: str,
    extraction: InvestmentExtraction,
    brief: GeographicBrief,
) -> RetrievalContext:
    """Construit la requête d'embedding selon le type de projet ET le score géo.

    Si le score est faible, enrichit avec implantation / zones prioritaires /
    développement régional — pas uniquement les mots-clés du projet.
    """
    profile = get_project_profile(extraction.project_type) if extraction.project_type else None

    ctx = RetrievalContext(
        original_question=question,
        project_type=extraction.project_type,
        project_label=extraction.project_label,
        governorate=extraction.governorate,
        has_project=profile is not None,
    )

    if not profile:
        ctx.embedding_query = question
        ctx.rerank_query = question
        return ctx

    keywords = list(profile.get("retrieval_keywords") or [])
    if not keywords:
        keywords = list(
            DEFAULT_RETRIEVAL_BY_TYPE.get(
                extraction.project_type or "",
                profile.get("keywords", []),
            )
        )

    tags = list(profile.get("retrieval_tags") or [])
    if not tags:
        tags = list(DEFAULT_TAGS_BY_TYPE.get(extraction.project_type or "", []))

    enrichment: List[str] = []
    if brief.is_low_score or brief.score < LOW_GEO_SCORE_THRESHOLD:
        enrichment = list(LOW_SCORE_RETRIEVAL_KEYWORDS)
        for tag in LOW_SCORE_RETRIEVAL_TAGS:
            if tag not in tags:
                tags.append(tag)
        logger.info(
            "Score géo faible (%.1f) → enrichissement retrieval : %s",
            brief.score,
            ", ".join(enrichment[:5]),
        )
    elif brief.attributes.get("development_region"):
        enrichment = [
            "développement régional",
            "zones de développement régional",
            "incitations régionales",
        ]

    # Dédupliquer en conservant l'ordre
    seen = set()
    merged_kw: List[str] = []
    for kw in keywords + enrichment:
        key = _normalize(kw)
        if key and key not in seen:
            seen.add(key)
            merged_kw.append(kw)

    ctx.retrieval_keywords = merged_kw
    ctx.retrieval_tags = [_normalize(t) for t in tags]

    stripped = _strip_governorate_from_question(question, extraction.governorate)
    ctx.embedding_query = " ".join(merged_kw) if merged_kw else stripped
    ctx.rerank_query = ctx.embedding_query

    logger.info(
        "Retrieval geo-aware | projet=%s | score=%.1f | embedding=%r",
        extraction.project_type,
        brief.score,
        ctx.embedding_query[:140],
    )
    return ctx
