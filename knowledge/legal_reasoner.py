"""Recherche juridique dans Qdrant — enrichissement uniquement (sans impact sur le score géographique)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

INVESTMENT_LEGAL_COLLECTIONS = (
    "investment_law",
    "investment_decrets",
)

EXCHANGE_LEGAL_COLLECTIONS = (
    "exchange_code",
    "exchange_decree",
    "exchange_circular",
)

# Classification des contenus juridiques (règles explicables)
LEGAL_TOPIC_PATTERNS: Dict[str, List[str]] = {
    "avantages": [
        r"\bavantages?\b",
        r"\bincitations?\b",
        r"\bprime(s)?\b",
        r"\bsubvention(s)?\b",
        r"\bexon[ée]ration(s)?\b",
        r"\bfiscal(es?)?\b",
    ],
    "conditions": [
        r"\bconditions?\b",
        r"\b[ée]ligibilit[ée]\b",
        r"\bcahier[-_\s]?des[-_\s]?charges\b",
        r"\bautorisation(s)?\b",
        r"\bagr[ée]ment(s)?\b",
    ],
    "financement": [
        r"\bfinancement(s)?\b",
        r"\bcr[ée]dit(s)?\b",
        r"\bfonds\b",
        r"\bpr[êe]t(s)?\b",
    ],
    "pme_startups": [
        r"\bpme\b",
        r"petites?\s+et\s+moyennes?\s+entreprises?",
        r"\bbfpm[e]\b",
        r"\bstartup(s)?\b",
    ],
    "energie_renouvelable": [
        r"\b[ée]nergies?\s+renouvelables?\b",
        r"\brenouvelable(s)?\b",
        r"\bsolaire(s)?\b",
        r"\bphotovolta[ïi]que(s)?\b",
        r"\b[ée]olien(ne)?s?\b",
    ],
    "developpement_regional": [
        r"\bd[ée]veloppement\s+r[ée]gional\b",
        r"\bzone(s)?\s+de\s+d[ée]veloppement\b",
    ],
    "export_incentives": [
        r"\bexportatrices?\b",
        r"\btotalement\s+exportatrices?\b",
        r"\bcommerce\s+ext[ée]rieur\b",
        r"\bexportation.{0,50}(?:incitation|avantage|prime|exon[ée]ration)\b",
        r"\b(?:incitation|avantage|prime|exon[ée]ration).{0,50}exportation\b",
    ],
    "retrait_avantages": [
        r"\bmanquement\b",
        r"n.{0,2}ayant\s+pas\s+respecte",
        r"\bnon[- ]?respect\b",
        r"perte\s+du\s+benefice",
        r"retrait\s+de\s+l.{0,2}avantage",
        r"revis(?:er|e[rs]?|ion).{0,30}redress|redress(?:er|e[rs]?|ement)",
        r"remise\s+en\s+cause",
        r"\bcaducit|\bdecheance\b",
    ],
    "obligations_documentaires": [
        r"presenter\s+le\s+document",
        r"\battestations?\b",
        r"pieces\s+justificatives",
        r"justifie\s+l.{0,2}operation",
        r"\bapurement\b",
        r"tenus?\s+de\s+(?:presenter|remettre|fournir|deposer)",
    ],
    "delais": [
        r"dans\s+un\s+delai",
        r"ne\s+depassant\s+pas",
        r"dans\s+les\s+\d+\s+jours",
        r"avant\s+l.{0,2}expiration",
        r"au\s+plus\s+tard",
    ],
    "sanctions": [
        r"\bpenalites?\b",
        r"\bamendes?\b",
        r"\bsanctions?\b",
        r"majorations?\s+de\s+retard",
        r"\bpassible\b",
    ],
    "definitions": [
        r"\bd[ée]finitions?\b",
        r"\best\s+entendu\b",
        r"\bconsid[ée]r[ée]\s+comme\b",
        r"\btitre\s+ii\b",
        r"\bstatut\b",
    ],
    "statut_resident": [
        r"\bpersonne\s+r[ée]sidante\b",
        r"\br[ée]sidant(?:e)?s?\s+(?:en\s+)?tunisie",
        r"\br[ée]gime\s+r[ée]sid",
    ],
    "statut_non_resident": [
        r"\bnon[- ]?r[ée]sid",
        r"\br[ée]gime\s+non[- ]?r[ée]sid",
    ],
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


@dataclass
class LegalArticle:
    reference: str
    article_label: str
    document: str
    fiscal_year: Optional[int]
    collection: str
    text_preview: str
    topics: List[str] = field(default_factory=list)


@dataclass
class LegalContext:
    articles: List[LegalArticle] = field(default_factory=list)
    collections_queried: List[str] = field(default_factory=list)
    topics_found: List[str] = field(default_factory=list)
    summary_points: List[str] = field(default_factory=list)


def _existing_collections(engine, names: List[str]) -> List[str]:
    existing: List[str] = []
    for name in names:
        try:
            if engine.client.collection_exists(name):
                existing.append(name)
        except Exception:
            continue
    return existing


def _resolve_collections(
    engine,
    years: Optional[list],
    *,
    is_exchange: bool = False,
) -> List[str]:
    collections = list(INVESTMENT_LEGAL_COLLECTIONS)
    year_to_collection = engine.list_year_collections()
    if years:
        collections.extend(year_to_collection[y] for y in years if y in year_to_collection)
    else:
        collections.extend(year_to_collection.values())

    if is_exchange:
        collections.extend(EXCHANGE_LEGAL_COLLECTIONS)

    seen: set = set()
    ordered: List[str] = []
    for name in collections:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return _existing_collections(engine, ordered)


def _build_reference(payload: Dict[str, Any]) -> str:
    parts: List[str] = []
    if payload.get("law_number"):
        parts.append(f"Loi n°{payload['law_number']}")
    if payload.get("decret_number"):
        parts.append(f"Décret n°{payload['decret_number']}")
    doc = payload.get("law_title") or payload.get("title") or payload.get("document")
    if doc:
        parts.append(str(doc))
    year = payload.get("fiscal_year") or payload.get("year")
    if year:
        parts.append(f"Année {year}")
    if payload.get("article_label"):
        parts.append(str(payload["article_label"]))
    return " | ".join(parts)


def _classify_legal_topics(text: str) -> List[str]:
    normalized = _normalize(text)
    topics: List[str] = []
    for topic, patterns in LEGAL_TOPIC_PATTERNS.items():
        if topic == "developpement_regional":
            from knowledge.regional_development_retrieval import is_zdr_civil_servant_noise

            matched = any(re.search(pattern, normalized, re.IGNORECASE) for pattern in patterns)
            if matched and not is_zdr_civil_servant_noise(text):
                topics.append(topic)
            continue
        if topic == "export_incentives":
            from knowledge.export_incentives_retrieval import chunk_mentions_export_incentives

            matched = any(re.search(pattern, normalized, re.IGNORECASE) for pattern in patterns)
            if matched and chunk_mentions_export_incentives(text):
                topics.append(topic)
            continue
        for pattern in patterns:
            if re.search(pattern, normalized, re.IGNORECASE):
                topics.append(topic)
                break
    return topics


def search_legal_context(
    question: str,
    *,
    years: Optional[list] = None,
    top_k: int = 8,
) -> LegalContext:
    """Legacy / Compatibility vector search for geographic explanation only.

    Uses ``embedding_query_from_context`` (non-plan path). Not the Control Plane
    Hybrid SoT — production retrieval goes through ``run_legal_retrieval``.
    """
    from Query_assistant import LegalAssistantEngine, detect_intent
    from knowledge.retrieval_scoring import (
        decompose_retrieval_query,
        embedding_query_from_context,
        filter_and_score_candidates,
        rerank_query_from_context,
    )

    engine = LegalAssistantEngine.get()
    intent = detect_intent(question)
    if years:
        intent["years"] = years

    retrieval_ctx = decompose_retrieval_query(question)
    intent["_retrieval_context"] = retrieval_ctx.to_dict()

    collections = _resolve_collections(engine, years, is_exchange=bool(intent.get("is_exchange")))
    if not collections:
        return LegalContext(collections_queried=[])

    detected_tags = intent.get("tags") or []
    fallback_expanded = expand_query(question, detected_tags)
    expanded_question = embedding_query_from_context(question, intent, fallback_expanded)
    dense_vec = engine.embed_dense(expanded_question)
    sparse_vec = engine.embed_sparse(expanded_question)

    candidates = engine._retrieve_from_qdrant(
        collections,
        dense_vec,
        sparse_vec,
        tag_filter=None,
        show_debug=False,
        rrf_limit=30,
    )

    filtered, _ = filter_and_score_candidates(candidates, retrieval_ctx, log=False)

    rerank_q = rerank_query_from_context(question, intent)
    reranked = engine._rerank(
        rerank_q,
        filtered,
        intent,
        show_debug=False,
        apply_threshold=False,
    )

    articles: List[LegalArticle] = []
    seen: set = set()
    all_topics: set = set()

    for payload in reranked[:top_k]:
        key = payload.get("article_key") or payload.get("article_label") or payload.get("point_id")
        if key in seen:
            continue
        seen.add(key)

        text = payload.get("chunk_text") or payload.get("full_article_text") or ""
        topics = _classify_legal_topics(text)
        all_topics.update(topics)

        articles.append(
            LegalArticle(
                reference=_build_reference(payload),
                article_label=str(payload.get("article_label", "")),
                document=str(payload.get("law_title") or payload.get("title") or ""),
                fiscal_year=payload.get("fiscal_year") or payload.get("year"),
                collection=str(payload.get("_collection", "")),
                text_preview=text[:300],
                topics=topics,
            )
        )

    summary_points = _build_summary_points(articles, all_topics)

    return LegalContext(
        articles=articles,
        collections_queried=collections,
        topics_found=sorted(all_topics),
        summary_points=summary_points,
    )


def _build_summary_points(articles: List[LegalArticle], topics: set) -> List[str]:
    points: List[str] = []
    topic_labels = {
        "avantages": "Des avantages ou incitations sont mentionnés dans les textes retrouvés.",
        "conditions": "Des conditions ou procédures d'éligibilité sont précisées.",
        "financement": "Des dispositifs de financement sont évoqués.",
        "energie_renouvelable": "Les énergies renouvelables sont explicitement visées.",
        "developpement_regional": "Des zones de développement régional sont mentionnées.",
        "export_incentives": "Des incitations liées à l'exportation ou aux entreprises exportatrices sont mentionnées.",
        "retrait_avantages": "Des cas de retrait ou de remise en cause des avantages sont mentionnés.",
        "obligations_documentaires": "Des obligations documentaires (attestations, justificatifs) sont prévues.",
        "delais": "Des délais légaux sont fixés par les textes.",
        "sanctions": "Des sanctions ou pénalités sont prévues.",
    }
    for topic in sorted(topics):
        if topic in topic_labels:
            points.append(topic_labels[topic])

    for article in articles[:5]:
        if article.topics:
            points.append(f"{article.reference} : {', '.join(article.topics)}.")
    return points[:8]
