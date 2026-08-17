"""Requête de retrieval orientée projet + filtrage / scoring métier avant rerank.

Architecture (P13–P16):
  - Control Plane production: Hybrid vectors use ``derived_search_query`` when
    ``_retrieval_plan_authoritative`` is set; ``RetrievalContext.embedding_query``
    is still built here for non-authoritative / legacy / debug consumers but is
    **not** fed to Dense/Sparse on that production path.
  - ``RetrievalContext.rerank_query`` owns CE rewrites for TVA / PME fiscal /
    ZDR / export / project (prepared once in ``decompose_retrieval_query``;
    reused by ``rerank_query_for_intent`` — P14).
  - Exchange / incentive-loss / comparison TAG expansions remain intentionally
    routed inside ``rerank_query_for_intent`` (not prepared here).

Le gouvernorat est retiré de la requête d'embedding (non-auth path).
Le score géographique reste géré ailleurs (geographic_reasoner).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from knowledge.governorate_seed_data import TUNISIAN_GOVERNORATES
from knowledge.project_profile_loader import detect_project_type, get_project_profile

logger = logging.getLogger(__name__)

INVESTMENT_COLLECTIONS = frozenset({"investment_law", "investment_decrets"})
EXCHANGE_COLLECTIONS = frozenset({
    "exchange_code",
    "exchange_decree",
    "exchange_circular",
})
COMPANY_COLLECTIONS = frozenset({"company_code"})

# Bonus métier sur le score RRF (règles explicables)
BUSINESS_TAG_BONUSES: Tuple[Tuple[str, float], ...] = (
    ("photovoltaique", 0.30),
    ("solaire", 0.25),
    ("energie", 0.20),
    ("renouvelable", 0.20),
    ("investissement", 0.15),
    ("production", 0.10),
    ("centrale", 0.10),
    ("electricite", 0.15),
    ("electrique", 0.10),
    ("primes", 0.10),
    ("incitation", 0.10),
    ("subvention", 0.10),
    ("developpement", 0.08),
    ("autorisation", 0.08),
)

# Tags / motifs hors domaine (éducation, budget local, etc.)
NOISE_TAG_KEYWORDS: frozenset[str] = frozenset({
    "education",
    "enseignement",
    "budget",
    "universite",
    "université",
    "college",
    "collège",
    "lycee",
    "lycée",
    "ecole",
    "école",
    "etablissement",
    "établissement",
    "scolaire",
    "hopital",
    "hôpital",
    "municipalite",
    "municipalité",
    "commune",
    "sport",
    "culture",
    "cinematographique",
})

NOISE_TEXT_PATTERNS: Tuple[re.Pattern, ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bcollege\b",
        r"\bcoll[eè]ge\b",
        r"\blyc[ée]e\b",
        r"\buniversit[ée]\b",
        r"\b[ée]tablissement(s)?\s+scolaire\b",
        r"\bbudget\b.+\b(etablissement|établissement|college|collège|lyc[ée]e|universit[ée])\b",
        r"\b[ée]cole\b",
        r"\bh[ôo]pital\b",
        r"\bmunicipalit[ée]\b",
        r"\bcommune\b",
        r"\benseignement\b",
    )
)

# Mots-clés métier génériques (investissement / énergie)
GENERIC_BUSINESS_KEYWORDS: frozenset[str] = frozenset({
    "investissement",
    "incitation",
    "prime",
    "subvention",
    "energie",
    "énergie",
    "renouvelable",
    "production",
    "centrale",
    "autorisation",
    "agrement",
    "agrément",
})

# Par défaut si profil sans retrieval_keywords explicites
DEFAULT_RETRIEVAL_BY_TYPE: Dict[str, List[str]] = {
    "photovoltaic": [
        "photovoltaïque",
        "centrale solaire",
        "énergie renouvelable",
        "production électrique",
        "investissement énergétique",
        "panneau solaire",
        "énergie solaire",
    ],
    "desalination": [
        "dessalement",
        "eau de mer",
        "station de dessalement",
        "investissement hydrique",
    ],
    "tourism": [
        "tourisme",
        "hôtellerie",
        "investissement touristique",
        "activités touristiques",
    ],
    "agriculture": [
        "agriculture",
        "investissement agricole",
        "exploitation agricole",
    ],
    "textile": [
        "textile",
        "industrie textile",
        "investissement industriel",
    ],
    "industry": [
        "industrie",
        "zone industrielle",
        "investissement industriel",
    ],
    "wind": [
        "éolien",
        "parc éolien",
        "énergie renouvelable",
        "production électrique",
    ],
}

DEFAULT_TAGS_BY_TYPE: Dict[str, List[str]] = {
    "photovoltaic": [
        "environnement_energie",
        "loi_investissement",
        "primes_aides",
        "investissement",
        "energie",
        "renouvelable",
        "solaire",
        "photovoltaique",
    ],
    "desalination": ["dessalement", "eau_ressources", "loi_investissement", "investissement"],
    "tourism": ["investissement", "loi_investissement"],
    "agriculture": ["agriculture_peche", "investissement", "loi_investissement"],
    "textile": ["investissement", "loi_investissement", "pme_startups"],
    "industry": ["investissement", "loi_investissement", "pme_startups"],
    "wind": ["environnement_energie", "investissement", "energie", "renouvelable"],
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower().strip()


def _strip_governorate_from_question(question: str, governorate: Optional[str]) -> str:
    """Retire le gouvernorat et les formulations de localisation."""
    text = question
    if governorate:
        for variant in {governorate, governorate.lower(), _normalize(governorate)}:
            text = re.sub(rf"\b{re.escape(variant)}\b", " ", text, flags=re.IGNORECASE)

    # Retirer toutes les variantes de gouvernorats tunisiens
    for gov in TUNISIAN_GOVERNORATES:
        text = re.sub(rf"\b{re.escape(_normalize(gov))}\b", " ", text, flags=re.IGNORECASE)

    text = re.sub(
        r"\b(?:gouvernorat|wilaya|r[ée]gion|dans|de|du|d')\s*(?:de|du|d')?\s*",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s+", " ", text).strip(" ,.;:!?")
    return text


@dataclass
class RetrievalContext:
    """Contexte de retrieval dérivé de la question Hybrid.

    Fields:
      embedding_query — local Dense/Sparse rewrite (geo-stripped / domain bits).
        Consumed via ``embedding_query_from_context`` only when the Hybrid call
        is **not** plan-authoritative. On Control Plane production the planner
        string is used instead; this field remains for legacy, tests, debug,
        and ``legal_reasoner``.
      rerank_query — CrossEncoder rewrite owned here for TVA / PME fiscal /
        ZDR / export / project. Selected by ``rerank_query_from_context`` and
        reused unchanged by ``rerank_query_for_intent``.
    """

    original_question: str
    project_type: Optional[str] = None
    project_label: str = ""
    governorate: Optional[str] = None
    retrieval_keywords: List[str] = field(default_factory=list)
    retrieval_tags: List[str] = field(default_factory=list)
    embedding_query: str = ""
    rerank_query: str = ""
    has_project: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_type": self.project_type,
            "project_label": self.project_label,
            "governorate": self.governorate,
            "retrieval_keywords": list(self.retrieval_keywords),
            "retrieval_tags": list(self.retrieval_tags),
            "embedding_query": self.embedding_query,
            "rerank_query": self.rerank_query,
            "has_project": self.has_project,
            "original_question": self.original_question,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RetrievalContext":
        return cls(
            original_question=str(data.get("original_question") or ""),
            project_type=data.get("project_type"),
            project_label=str(data.get("project_label") or ""),
            governorate=data.get("governorate"),
            retrieval_keywords=list(data.get("retrieval_keywords") or []),
            retrieval_tags=list(data.get("retrieval_tags") or []),
            embedding_query=str(data.get("embedding_query") or ""),
            rerank_query=str(data.get("rerank_query") or ""),
            has_project=bool(data.get("has_project")),
        )


def _is_fiscal_finance_question(question: str) -> bool:
    q = question or ""
    return bool(re.search(
        r"\btva\b|taxe\s+sur\s+la\s+valeur|exon[ée]ration|franchise\s+fiscale|"
        r"imp[ôo]t\s+sur|cr[ée]dit.{0,20}tva|suspension.{0,30}tva",
        q,
        re.I,
    ))


def decompose_retrieval_query(question: str) -> RetrievalContext:
    """Build RetrievalContext: project/geo metadata + embedding_query + rerank_query.

    Always populates ``embedding_query`` and ``rerank_query`` for the Hybrid
    ``question`` argument. Under plan-authoritative Hybrid, only ``rerank_query``
    (and metadata/filters) affect CE / business filters; ``embedding_query`` is
    not selected for vectors (see ``hybrid_search`` expanded_question branch).

    PME CE EXTRA is prepared here only when ``is_pme_fiscal_question`` (narrower
    than the for_intent fallback gate ``is_pme_beneficiary_question`` — intentional
    asymmetry; do not merge without a behaviour-preserving proof).
    """
    from investment_engine.geo.governorate_extractor import extract_governorate
    from investment_engine.domain_detection import detect_legal_domain

    governorate = extract_governorate(question)
    project_type = detect_project_type(question)
    profile = get_project_profile(project_type) if project_type else None
    domain = detect_legal_domain(question)

    ctx = RetrievalContext(
        original_question=question,
        project_type=project_type,
        governorate=governorate,
        has_project=profile is not None,
    )

    # Question fiscale pure (TVA, exonération…) sans localisation → pas de filtre « projet industrie »
    if domain == "finance" and not governorate and _is_fiscal_finance_question(question):
        from knowledge.tva_retrieval import (
            is_tva_question,
            tva_embedding_bits,
            tva_rerank_query,
        )
        from tag_utils import detect_tags_in_query

        if is_tva_question(question) or re.search(r"taux\s+r[ée]duit", question, re.I):
            fiscal_bits = tva_embedding_bits(question)
            ctx.rerank_query = tva_rerank_query(question)
        else:
            from knowledge.pme_retrieval import is_pme_fiscal_question, pme_embedding_bits, pme_rerank_query

            if is_pme_fiscal_question(question):
                # Context-owned PME fiscal EXTRA (narrower gate than for_intent
                # fallback is_pme_beneficiary_question — intentional, P16).
                fiscal_bits = pme_embedding_bits(question)
                ctx.rerank_query = pme_rerank_query(question)
            else:
                fiscal_bits = [question.strip()]
                if re.search(r"exon[ée]ration", question, re.I):
                    fiscal_bits.append("exonération fiscale avantage fiscal")
                if re.search(r"[ée]quipement|industriel|machine", question, re.I):
                    fiscal_bits.append("équipements industriels investissement")
                tags = detect_tags_in_query(question)
                if "tva" in tags:
                    fiscal_bits.append("taxe sur la valeur ajoutée taux régime")
                ctx.rerank_query = question.strip()

        ctx.has_project = False
        ctx.embedding_query = " ".join(dict.fromkeys(fiscal_bits))
        logger.info(
            "Retrieval fiscal LF | embedding=%r",
            ctx.embedding_query[:120],
        )
        return ctx

    if not profile:
        from knowledge.regional_development_retrieval import (
            is_regional_development_question,
            regional_development_embedding_bits,
            regional_development_rerank_query,
        )

        if is_regional_development_question(question):
            ctx.embedding_query = " ".join(
                regional_development_embedding_bits(question, project_type=project_type)
            )
            ctx.rerank_query = regional_development_rerank_query(question)
            logger.info(
                "Retrieval ZDR (sans projet) | embedding=%r",
                ctx.embedding_query[:140],
            )
            return ctx

        from knowledge.export_incentives_retrieval import (
            export_incentives_embedding_bits,
            export_incentives_rerank_query,
            is_export_incentives_question,
        )

        if is_export_incentives_question(question):
            ctx.embedding_query = " ".join(export_incentives_embedding_bits(question))
            ctx.rerank_query = export_incentives_rerank_query(question)
            from knowledge.export_incentives_retrieval import export_incentives_retrieval_keywords

            ctx.retrieval_keywords = export_incentives_retrieval_keywords()
            logger.info(
                "Retrieval export incitations | embedding=%r",
                ctx.embedding_query[:140],
            )
            return ctx

        ctx.embedding_query = question
        ctx.rerank_query = question
        return ctx

    ctx.project_label = profile.get("label", project_type or "")

    keywords = list(profile.get("retrieval_keywords") or [])
    if not keywords:
        keywords = list(DEFAULT_RETRIEVAL_BY_TYPE.get(project_type or "", profile.get("keywords", [])))

    tags = list(profile.get("retrieval_tags") or [])
    if not tags:
        tags = list(DEFAULT_TAGS_BY_TYPE.get(project_type or "", []))

    ctx.retrieval_keywords = keywords
    ctx.retrieval_tags = [_normalize(t) for t in tags]

    from knowledge.regional_development_retrieval import (
        is_regional_development_question,
        regional_development_embedding_bits,
        regional_development_rerank_query,
        regional_development_retrieval_keywords,
    )

    if is_regional_development_question(question):
        regional_kw = regional_development_retrieval_keywords()
        ctx.retrieval_keywords = list(dict.fromkeys(list(keywords) + regional_kw))
        ctx.embedding_query = " ".join(
            regional_development_embedding_bits(question, project_type=project_type)
        )
        ctx.rerank_query = regional_development_rerank_query(question)
        logger.info(
            "Retrieval ZDR | projet=%s | embedding=%r",
            project_type,
            ctx.embedding_query[:140],
        )
        return ctx

    # Requête embedding = concepts métier uniquement (PAS le gouvernorat)
    stripped = _strip_governorate_from_question(question, governorate)
    keyword_line = " ".join(keywords)
    ctx.embedding_query = keyword_line if keyword_line else stripped
    ctx.rerank_query = ctx.embedding_query

    logger.info(
        "Retrieval décomposé | projet=%s | gouvernorat=%s (exclu embedding) | embedding=%r",
        project_type,
        governorate,
        ctx.embedding_query[:120],
    )
    return ctx


def _chunk_tags(chunk: Dict[str, Any]) -> Set[str]:
    raw = chunk.get("tags") or []
    if isinstance(raw, str):
        raw = [raw]
    return {_normalize(str(t)) for t in raw if t}


def _chunk_text(chunk: Dict[str, Any]) -> str:
    parts = [
        chunk.get("theme") or "",
        chunk.get("article_label") or "",
        chunk.get("chunk_text") or "",
        chunk.get("search_text") or "",
    ]
    return _normalize(" ".join(p for p in parts if p))


def _has_noise_text(text: str) -> bool:
    return any(p.search(text) for p in NOISE_TEXT_PATTERNS)


def _tags_are_noise_only(tags: Set[str]) -> bool:
    if not tags:
        return False
    for tag in tags:
        if not any(noise in tag or tag in _normalize(noise) for noise in NOISE_TAG_KEYWORDS):
            return False
    return True


def _keyword_in_text(text: str, keywords: List[str]) -> bool:
    for kw in keywords:
        nkw = _normalize(kw)
        if nkw and nkw in text:
            return True
    return False


def _tag_intersection(chunk_tags: Set[str], project_tags: Set[str]) -> Set[str]:
    matched: Set[str] = set()
    for ct in chunk_tags:
        for pt in project_tags:
            if pt in ct or ct in pt:
                matched.add(ct)
    return matched


def _has_business_tag(chunk_tags: Set[str], text: str) -> bool:
    for tag, _bonus in BUSINESS_TAG_BONUSES:
        if any(tag in ct for ct in chunk_tags):
            return True
    if _keyword_in_text(text, list(GENERIC_BUSINESS_KEYWORDS)):
        return True
    return False


def _is_investment_collection(chunk: Dict[str, Any]) -> bool:
    coll = chunk.get("collection") or chunk.get("_collection") or ""
    return _normalize(str(coll)) in {_normalize(c) for c in INVESTMENT_COLLECTIONS}


def should_keep_chunk(chunk: Dict[str, Any], ctx: RetrievalContext) -> Tuple[bool, str]:
    """Filtre avant rerank — True si le chunk est dans le domaine métier."""
    if not ctx.has_project:
        return True, "pas de filtre projet"

    text = _chunk_text(chunk)
    tags = _chunk_tags(chunk)
    project_tags = set(ctx.retrieval_tags)
    tag_match = _tag_intersection(tags, project_tags)

    if tag_match:
        return True, f"tags métier: {', '.join(sorted(tag_match)[:3])}"

    if _keyword_in_text(text, ctx.retrieval_keywords):
        return True, "mot-clé métier dans le texte"

    if _is_investment_collection(chunk) and _has_business_tag(tags, text):
        return True, "collection investissement + contenu métier"

    # Rejet : bruit pur (éducation, budget scolaire, etc.)
    if _tags_are_noise_only(tags) or (_has_noise_text(text) and not _has_business_tag(tags, text)):
        return False, "chunk hors domaine (éducation/budget/municipal — tags ou texte)"

    # Rejet : mention géographique seule (ex. « collège de Jendouba »)
    if ctx.governorate:
        gov_norm = _normalize(ctx.governorate)
        if gov_norm in text and not _has_business_tag(tags, text):
            if not _keyword_in_text(text, ctx.retrieval_keywords):
                return False, f"mention locale « {ctx.governorate} » sans contenu métier"

    # Pas d'intersection tags projet et pas de mot-clé métier → rejet
    if not tag_match and not _keyword_in_text(text, ctx.retrieval_keywords):
        if not (_is_investment_collection(chunk) and _has_business_tag(tags, text)):
            if tags:
                return False, f"tags sans intersection métier: {', '.join(sorted(tags)[:4])}"
            return False, "aucun tag ni mot-clé métier"

    return True, "conservé (contenu métier)"


def compute_business_bonus(chunk: Dict[str, Any]) -> Tuple[float, List[str]]:
    """Calcule business_bonus et la liste des raisons."""
    tags = _chunk_tags(chunk)
    text = _chunk_text(chunk)
    bonus = 0.0
    reasons: List[str] = []
    seen: Set[str] = set()

    for tag_key, weight in BUSINESS_TAG_BONUSES:
        if tag_key in seen:
            continue
        if any(tag_key in ct for ct in tags) or tag_key in text:
            bonus += weight
            reasons.append(f"+{weight:.2f} ({tag_key})")
            seen.add(tag_key)

    return bonus, reasons


def compute_noise_penalty(chunk: Dict[str, Any]) -> Tuple[float, Optional[str]]:
    """Pénalité si chunk bruit sans tag métier."""
    tags = _chunk_tags(chunk)
    text = _chunk_text(chunk)

    is_noise = _has_noise_text(text) or _tags_are_noise_only(tags)
    has_business = _has_business_tag(tags, text)

    if is_noise and not has_business:
        return 0.5, "bruit (éducation/budget/municipal) sans tag métier"
    return 0.0, None


def filter_and_score_candidates(
    candidates: List[Dict[str, Any]],
    ctx: RetrievalContext,
    *,
    intent: Optional[Dict[str, Any]] = None,
    log: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    """Filtre + bonus/pénalité métier AVANT reranker."""
    if intent and intent.get("is_tre_general"):
        for chunk in candidates:
            chunk["business_bonus"] = 0.0
            chunk["business_penalty"] = 0.0
            chunk["final_score"] = chunk.get("rrf_score", 0.0)
        return candidates, []

    if intent and intent.get("is_exchange") and intent.get("exchange_topic"):
        from knowledge.exchange_topics import filter_candidates_by_topic

        prepped = []
        for chunk in candidates:
            c = dict(chunk)
            c["business_bonus"] = 0.0
            c["business_penalty"] = 0.0
            c["final_score"] = float(c.get("rrf_score") or 0.0)
            prepped.append(c)
        return filter_candidates_by_topic(prepped, intent)

    if not ctx.has_project:
        for chunk in candidates:
            chunk["business_bonus"] = 0.0
            chunk["business_penalty"] = 0.0
            chunk["final_score"] = chunk.get("rrf_score", 0.0)
        return candidates, []

    kept: List[Dict[str, Any]] = []
    reject_log: List[Dict[str, str]] = []

    for chunk in candidates:
        keep, reason = should_keep_chunk(chunk, ctx)
        pid = str(chunk.get("point_id", ""))[:12]
        article = chunk.get("article_label", "")

        if not keep:
            entry = {"point_id": pid, "article": article, "action": "REJET", "reason": reason}
            reject_log.append(entry)
            if log:
                logger.info("REJET chunk %s %s — %s", pid, article, reason)
            continue

        bonus, bonus_reasons = compute_business_bonus(chunk)
        penalty, penalty_reason = compute_noise_penalty(chunk)

        rrf = float(chunk.get("rrf_score", 0.0))
        final_score = rrf + bonus - penalty

        chunk["business_bonus"] = round(bonus, 4)
        chunk["business_penalty"] = round(penalty, 4)
        chunk["final_score"] = round(final_score, 4)
        chunk["filter_keep_reason"] = reason

        if log and (bonus > 0 or penalty > 0):
            logger.info(
                "BONUS chunk %s %s | rrf=%.4f bonus=%.2f penalty=%.2f final=%.4f | %s | %s",
                pid,
                article,
                rrf,
                bonus,
                penalty,
                final_score,
                "; ".join(bonus_reasons),
                penalty_reason or "",
            )

        kept.append(chunk)

    # Trier par final_score avant rerank
    kept.sort(key=lambda c: c.get("final_score", c.get("rrf_score", 0)), reverse=True)

    if log:
        logger.info(
            "Filtrage métier : %d/%d chunks conservés (%d rejets)",
            len(kept),
            len(candidates),
            len(reject_log),
        )

    return kept, reject_log


def rerank_query_from_context(question: str, intent: Dict) -> str:
    """Select prepared CE rewrite from RetrievalContext when specialized.

    Returns ``context.rerank_query`` for project or when it differs from the
    hybrid ``question`` (TVA, PME, ZDR, export, …). Does not append or
    re-enrich — ``rerank_query_for_intent`` must reuse this string as-is.
    """
    ctx_dict = intent.get("_retrieval_context") or {}
    rq = (ctx_dict.get("rerank_query") or "").strip()
    if rq and (ctx_dict.get("has_project") or rq.casefold() != (question or "").strip().casefold()):
        return rq
    return question


def embedding_query_from_context(question: str, intent: Dict, fallback_expanded: str) -> str:
    """Select embedding string for **non-authoritative** Hybrid / legal_reasoner.

    Not used when ``_retrieval_plan_authoritative`` is True (planner
    ``derived_search_query`` is the vector query). Still required for standalone
    QueryAssistant, legacy orchestrator, tests, and ``legal_reasoner``.
    """
    ctx_dict = intent.get("_retrieval_context") or {}
    eq = (ctx_dict.get("embedding_query") or "").strip()
    if not eq:
        return fallback_expanded
    # Projet structuré OU rewrite distinct de la question brute (TVA, ZDR, export…)
    if ctx_dict.get("has_project"):
        return eq
    if eq.casefold() != (question or "").strip().casefold():
        return eq
    return fallback_expanded
