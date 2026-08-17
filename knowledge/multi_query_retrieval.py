"""Multi-query retrieval — questions générales → sous-requêtes spécialisées."""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from knowledge.exchange_query_builder import (
    _match_exchange_profile,
    _normalize_for_match,
    is_import_equipment_question,
)
from knowledge.person_type_extraction import ABROAD_LOCATION_RE

# Questions volontairement vagues (avantages, droits, etc.)
_GENERAL_QUESTION_RE = re.compile(
    r"(?:"
    r"quels?\s+sont\s+(?:mes|nos)\s+(?:avantages|droits|benefices|facilites)|"
    r"quelles?\s+sont\s+(?:mes|nos)\s+(?:avantages|droits|benefices|facilites)|"
    r"quels?\s+(?:avantages|droits|benefices)\s+(?:ai[- ]?je|avons[- ]?nous|j['']?ai)|"
    r"a\s+quoi\s+(?:ai[- ]?je|avons[- ]?nous|j['']?ai)\s+droit|"
    r"mes\s+(?:avantages|droits|facilites)|"
    r"qu['']est[- ]ce\s+que\s+(?:je|nous)\s+(?:peut|pouvons)|"
    r"que\s+(?:me|nous)\s+(?:est[- ]?il|sont[- ]?ils)\s+(?:permis|autorise|accorde)"
    r")",
    re.IGNORECASE,
)

# Opération juridique précise → pas une question « générale »
_SPECIFIC_OPERATION_RE = re.compile(
    r"(?:"
    r"compte\s+(?:en\s+)?devise|ouvrir\s+(?:un\s+)?compte|"
    r"export(?:ation|ateur)|import(?:ation|ateur)|"
    r"transfert|rapatri(?:er|ement)|"
    r"\bimporter\b|\bimport(?:ation|ateur)\b|"
    r"investir|investissement|"
    r"allocation|voyage|etudes?|"
    r"vehicule|voiture|"
    r"lettre\s+de\s+credit|remise\s+documentaire|"
    r"paiement\s+fournisseur|"
    r"franchise\s+douaniere|"
    r"circulaire\s+\d|article\s+\d"
    r")",
    re.IGNORECASE,
)

_TRE_CONTEXT_RE = re.compile(
    r"(?:"
    r"\btre\b|"
    rf"tunisi?en(?:ne)?s?\s+resid(?:ent|ant|e)?(?:s)?\s+{ABROAD_LOCATION_RE}|"
    rf"resid(?:ent|ant|e)?(?:s)?\s+{ABROAD_LOCATION_RE}|"
    r"\bdiaspora\b|"
    r"expatrie(?:e|s)?|"
    r"retour\s+definitif|"
    r"non[- ]?resident\s+tunisien|"
    r"tunisien(?:ne)?s?\s+non[- ]?resident"
    r")",
    re.IGNORECASE,
)

# Sous-requêtes importation d'équipement / matériel industriel
_IMPORT_EQUIPMENT_SUB_QUERIES: tuple[str, ...] = (
    "importation équipement industriel",
    "bien d'équipement importation",
    "équipement de production importation",
    "matériel industriel importation",
    "importation investissement équipement",
    "règlement importation intermédiaire agréé",
    "domiciliation importation",
    "Code des changes importation",
    "circulaire BCT importation paiement",
    "exonération douane matériel industriel",
    "TVA équipement industriel",
)

# Conservé pour compat / PME ; le chemin TVA principal passe par tva_retrieval.
_FISCAL_TVA_SUB_QUERIES: tuple[str, ...] = (
    "TVA taxe sur la valeur ajoutée taux",
    "Est réduit le taux de la taxe sur la valeur ajoutée",
    "taux réduit TVA produits loi de finances",
    "exonération TVA équipements industriels loi de finances",
    "suspension taxe sur la valeur ajoutée investissement industriel",
    "TVA importation équipements machines industrielles",
    "attestation suspension TVA équipement",
)

MAX_MULTI_QUERY_POOL = 80


def is_general_legal_question(question: str) -> bool:
    """True si la question est trop vague pour une seule recherche vectorielle."""
    normalized = _normalize_for_match(question)
    if not normalized:
        return False
    if not _GENERAL_QUESTION_RE.search(normalized):
        return False
    if _SPECIFIC_OPERATION_RE.search(normalized):
        return False
    return True


def _is_tre_context(question: str) -> bool:
    from knowledge.exchange_topics import is_comparaison_resident_non_resident
    from knowledge.person_type_extraction import is_resident_in_tunisia, is_tre_person_question

    if is_comparaison_resident_non_resident(question):
        return False

    if is_resident_in_tunisia(question):
        return False
    if is_tre_person_question(question):
        return True
    normalized = _normalize_for_match(question)
    if _match_exchange_profile(question) == "tre_resident_etranger":
        return True
    return bool(_TRE_CONTEXT_RE.search(normalized))


def is_tre_context(question: str) -> bool:
    """True si la question évoque un Tunisien résident à l'étranger (TRE)."""
    return _is_tre_context(question)


def is_tre_general_question(question: str) -> bool:
    """Question TRE vague (multi-query + lois de finances)."""
    return _is_tre_context(question) and is_general_legal_question(question)


def tre_general_dual_sub_queries() -> tuple[List[str], List[str]]:
    """Legacy hook: TRE expansion is owned exclusively by RetrievalPlanner."""
    return [], []


def build_retrieval_sub_queries(
    user_question: str,
    *,
    legal_domain: Optional[str] = None,
) -> List[str]:
    """Retourne les sous-requêtes d'embedding.

    - Question précise → ``[question originale]`` (recherche unique).
    - Question générale avec contexte TRE → sous-requêtes spécialisées TRE
      (avantages, fiscalité, franchise, comptes, transferts, textes applicables).
    - Autre question générale → ``[question originale]`` (pas de multi-query).
    """
    original = (user_question or "").strip()
    if not original:
        return []

    if legal_domain == "exchange" and is_import_equipment_question(original):
        subs = [original, *list(_IMPORT_EQUIPMENT_SUB_QUERIES)]
        seen: set = set()
        out: List[str] = []
        for sq in subs:
            key = _normalize_for_match(sq)
            if key not in seen:
                seen.add(key)
                out.append(sq)
        return out

    from knowledge.pme_retrieval import is_pme_beneficiary_question, pme_sub_queries

    if is_pme_beneficiary_question(original):
        subs = [original, *pme_sub_queries(original)]
        if legal_domain == "finance" and re.search(
            r"\btva\b|taxe\s+sur\s+la\s+valeur|exon[ée]ration|fiscal",
            original,
            re.I,
        ):
            subs.extend(
                q for q in _FISCAL_TVA_SUB_QUERIES
                if "pme" in q.lower() or "industriel" in q.lower()
            )
        seen_pme: set = set()
        out_pme: List[str] = []
        for sq in subs:
            key = _normalize_for_match(sq)
            if key not in seen_pme:
                seen_pme.add(key)
                out_pme.append(sq)
        return out_pme

    from knowledge.incentive_loss_retrieval import (
        incentive_loss_sub_queries,
        is_incentive_loss_question,
    )

    if is_incentive_loss_question(original):
        subs = [original, *incentive_loss_sub_queries()]
        seen_loss: set = set()
        out_loss: List[str] = []
        for sq in subs:
            key = _normalize_for_match(sq)
            if key not in seen_loss:
                seen_loss.add(key)
                out_loss.append(sq)
        return out_loss

    from knowledge.regional_development_retrieval import (
        is_regional_development_question,
        regional_development_sub_queries,
    )

    if is_regional_development_question(original):
        subs = [original, *regional_development_sub_queries()]
        seen_zdr: set = set()
        out_zdr: List[str] = []
        for sq in subs:
            key = _normalize_for_match(sq)
            if key not in seen_zdr:
                seen_zdr.add(key)
                out_zdr.append(sq)
        return out_zdr

    from knowledge.export_incentives_retrieval import (
        export_incentives_sub_queries,
        is_export_incentives_question,
    )

    if is_export_incentives_question(original):
        subs = [original, *export_incentives_sub_queries()]
        seen_exp: set = set()
        out_exp: List[str] = []
        for sq in subs:
            key = _normalize_for_match(sq)
            if key not in seen_exp:
                seen_exp.add(key)
                out_exp.append(sq)
        return out_exp

    if legal_domain in ("finance", "exchange") and _is_tre_context(original):
        return [original]

    from knowledge.tva_retrieval import is_tva_question, tva_sub_queries

    if legal_domain == "finance" and (
        is_tva_question(original)
        or re.search(r"exon[ée]ration|taux\s+r[ée]duit", original, re.I)
    ):
        if is_tva_question(original) or re.search(r"taux\s+r[ée]duit", original, re.I):
            return tva_sub_queries(original)
        subs = [original, *list(_FISCAL_TVA_SUB_QUERIES)]
        seen_f: set = set()
        out_f: List[str] = []
        for sq in subs:
            key = _normalize_for_match(sq)
            if key not in seen_f:
                seen_f.add(key)
                out_f.append(sq)
        return out_f

    if _is_tre_context(original) and is_general_legal_question(original):
        return [original]

    if not is_general_legal_question(original):
        return [original]

    return [original]


def merge_multi_query_candidates(
    candidate_lists: List[List[Dict]],
    *,
    max_pool: int = MAX_MULTI_QUERY_POOL,
) -> List[Dict]:
    """Fusionne les candidats de plusieurs recherches hybrides.

    Déduplique par ``point_id``, conserve le meilleur ``rrf_score``,
    trie par score décroissant et limite la taille du pool avant rerank.
    """
    by_id: Dict[str, Dict] = {}
    for candidates in candidate_lists:
        for chunk in candidates:
            pid = chunk.get("point_id")
            if not pid:
                continue
            existing = by_id.get(pid)
            if existing is None or chunk.get("rrf_score", 0) > existing.get("rrf_score", 0):
                by_id[pid] = dict(chunk)

    merged = sorted(by_id.values(), key=lambda c: c.get("rrf_score", 0), reverse=True)
    if max_pool > 0:
        return merged[:max_pool]
    return merged


__all__ = [
    "MAX_MULTI_QUERY_POOL",
    "build_retrieval_sub_queries",
    "is_general_legal_question",
    "is_tre_general_question",
    "merge_multi_query_candidates",
    "tre_general_dual_sub_queries",
]
