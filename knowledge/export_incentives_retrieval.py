"""Retrieval ciblé — incitations / avantages pour entreprises exportatrices."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List

from knowledge.export_terms import (
    export_embedding_phrases,
    export_rerank_suffix,
    export_retrieval_keywords,
    normalize_export_text,
    text_mentions_export_vocabulary,
)

_EXPORT_INCENTIVES_Q_RE = re.compile(
    r"(?:"
    r"entreprises?\s+(?:totalement\s+)?exportatrices?|"
    r"exportatrices?\s+(?:beneficient|b[ée]n[ée]ficient|ont\s+droit|peuvent)|"
    r"incitations?.{0,40}export(?:ation|atrice|ateur)?|"
    r"export(?:ation|atrice|ateur)?.{0,40}incitations?|"
    r"avantages?.{0,40}export(?:ation|atrice|ateur)?|"
    r"export(?:ation|atrice|ateur)?.{0,40}(?:avantages?|incitations?|primes?)|"
    r"regime\s+(?:fiscal\s+)?(?:des\s+)?export(?:ation|atrice|ateur)?|"
    r"commerce\s+exterieur.{0,40}(?:incitation|avantage|prime)|"
    r"commerce\s+international.{0,40}(?:incitation|avantage|prime)"
    r")",
    re.I,
)

_EXCHANGE_OPERATION_ONLY_RE = re.compile(
    r"(?:"
    r"conserver\s+(?:les\s+)?devises|rapatri(?:er|ement)|"
    r"compte\s+en\s+devises|recettes\s+d['']exportation|"
    r"delai\s+de\s+rapatriement|paiement\s+fournisseur"
    r")",
    re.I,
)

_EXPORT_INCENTIVE_NOISE_RE = re.compile(
    r"(?:"
    r"coronavirus|covid[- ]?19|"
    r"entreprises?\s+touristiques?|secteur\s+de\s+l['']artisanat|"
    r"bourse\s+des\s+valeurs\s+mobilieres|marche\s+alternatif|"
    r"promoteurs?\s+de\s+petites\s+et\s+moyennes|bfpme|"
    r"fonds\s+de\s+promotion\s+et\s+de\s+decentralisation\s+industrielles"
    r")",
    re.I,
)

_COMPANY_SPECIFIC_EXONERATION_RE = re.compile(
    r"(?:"
    r"el\s+fouladh|siderurgie|tunisienne\s+de\s+siderurgie|"
    r"societe\s+.+\s+est\s+exoneree|"
    r"est\s+exoneree\s+la\s+societe"
    r")",
    re.I,
)

_STRONG_EXPORT_INCENTIVE_RE = re.compile(
    r"(?:"
    r"totalement\s+exportatrices?|"
    r"entreprises?\s+(?:totalement\s+)?exportatrices?"
    r")",
    re.I,
)

_EXPORT_SUB_QUERIES: tuple[str, ...] = tuple(
    dict.fromkeys([
        "entreprises exportatrices incitations fiscales loi de finances",
        "entreprises totalement exportatrices avantages fiscaux",
        "exportation incitations investissement prime",
        "commerce extérieur avantages entreprises exportatrices",
        "commerce international régime fiscal export",
        "régime fiscal entreprises exportatrices exonération",
        "loi investissement entreprises exportatrices incitations",
        "totalement exportatrice prime aide financière",
        "marchés étrangers incitations exportation",
        "vente à l'étranger avantages fiscaux export",
        "loi de finances 2022 entreprises totalement exportatrices incitations",
        "article 25 entreprises exportatrices exonération impôt sociétés",
    ])
)

_EXPORT_PRIORITY_SUB_QUERIES: tuple[str, ...] = (
    "entreprises totalement exportatrices avantages fiscaux",
    "totalement exportatrice prime aide financière",
    "loi de finances 2022 entreprises totalement exportatrices incitations",
    "article 25 entreprises exportatrices exonération impôt sociétés",
)

_SUPPLEMENT_RRF_FLOOR = 0.034


def _normalize(text: str) -> str:
    return normalize_export_text(text)


def is_export_incentives_question(question: str) -> bool:
    q = _normalize(question)
    if not re.search(r"incitation|avantage|prime|benefic|regime", q, re.I):
        return False
    has_export = bool(
        _EXPORT_INCENTIVES_Q_RE.search(q)
        or text_mentions_export_vocabulary(q, require_incentive_context=False)
        or re.search(r"\bexport\b", q)
    )
    if not has_export:
        return False
    if _EXCHANGE_OPERATION_ONLY_RE.search(q) and not re.search(
        r"incitation|avantage|prime|fiscal|benefic",
        q,
        re.I,
    ):
        return False
    return True


def chunk_mentions_export_incentives(text: str) -> bool:
    """Vocabulaire export + contexte incitation pour termes génériques (exportation, export)."""
    return text_mentions_export_vocabulary(text, require_incentive_context=True)


def chunk_mentions_strong_export_incentives(text: str) -> bool:
    """Termes forts (exportatrice / totalement exportatrice) avec contexte incitation."""
    blob = _normalize(text)
    if not _STRONG_EXPORT_INCENTIVE_RE.search(blob):
        return False
    return chunk_mentions_export_incentives(text)


def chunk_mentions_export_vocabulary(text: str) -> bool:
    """Vocabulaire export sans exiger le contexte incitation (scan corpus)."""
    return text_mentions_export_vocabulary(text, require_incentive_context=False)


def is_export_incentives_noise(text: str, *, question: str = "") -> bool:
    if question and not is_export_incentives_question(question):
        return False
    blob = text or ""
    if chunk_mentions_export_incentives(blob):
        return False
    if _EXPORT_INCENTIVE_NOISE_RE.search(blob):
        return True
    if re.search(r"\bpme\b|petites\s+et\s+moyennes", blob, re.I):
        return True
    return False


def is_company_specific_export_exoneration(text: str) -> bool:
    """Exonérations nominatives (EL FOULADH, sidérurgie…) hors régime exportatrice général."""
    return bool(_COMPANY_SPECIFIC_EXONERATION_RE.search(text or ""))


def export_incentives_sub_queries() -> List[str]:
    return list(_EXPORT_SUB_QUERIES)


def export_priority_sub_queries() -> List[str]:
    return list(_EXPORT_PRIORITY_SUB_QUERIES)


def export_incentives_retrieval_keywords() -> List[str]:
    return export_retrieval_keywords()


def export_incentives_embedding_bits(question: str) -> List[str]:
    bits = export_embedding_phrases() + export_retrieval_keywords() + [
        "entreprises exportatrices incitations",
        "loi de finances commerce extérieur",
    ]
    q = (question or "").strip()
    if q:
        bits.append(q)
    seen: set[str] = set()
    out: List[str] = []
    for item in bits:
        key = _normalize(item)
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def export_incentives_rerank_query(question: str) -> str:
    base = (question or "").strip()
    return f"{base} {export_rerank_suffix()}".strip()


def _chunk_text_blob(chunk: Dict[str, Any]) -> str:
    return " ".join(
        str(chunk.get(k) or "")
        for k in ("theme", "chunk_text", "full_article_text", "article_label", "title")
    )


def supplement_export_incentive_candidates(
    candidates: List[Dict[str, Any]],
    *,
    question: str,
    retrieve_fn: Callable[[str], List[Dict[str, Any]]],
    max_add: int = 24,
) -> List[Dict[str, Any]]:
    """Injecte des chunks export prioritaires absents du pool fusionné multi-query."""
    if not is_export_incentives_question(question):
        return candidates

    by_id: Dict[str, Dict[str, Any]] = {
        str(c["point_id"]): dict(c)
        for c in candidates
        if c.get("point_id")
    }
    added = 0
    for sub_query in export_priority_sub_queries():
        for chunk in retrieve_fn(sub_query):
            pid = chunk.get("point_id")
            if not pid:
                continue
            pid_s = str(pid)
            if pid_s in by_id:
                continue
            text = _chunk_text_blob(chunk)
            if not chunk_mentions_export_incentives(text):
                continue
            if is_company_specific_export_exoneration(text):
                continue
            enriched = dict(chunk)
            enriched["rrf_score"] = max(
                float(enriched.get("rrf_score") or 0.0),
                _SUPPLEMENT_RRF_FLOOR,
            )
            enriched["_export_supplement"] = True
            by_id[pid_s] = enriched
            added += 1
            if added >= max_add:
                break
        if added >= max_add:
            break

    return sorted(by_id.values(), key=lambda c: c.get("rrf_score", 0.0), reverse=True)


def filter_export_incentive_chunks(
    chunks: List[Dict[str, Any]],
    *,
    question: str,
) -> List[Dict[str, Any]]:
    if not is_export_incentives_question(question):
        return chunks
    kept: List[Dict[str, Any]] = []
    for chunk in chunks:
        text = _chunk_text_blob(chunk)
        if is_export_incentives_noise(text, question=question):
            continue
        kept.append(chunk)
    return kept


def apply_export_incentives_rerank_adjustment(
    chunks: List[Dict[str, Any]],
    *,
    question: str,
    strong_boost: float = 0.38,
    boost: float = 0.24,
    weak_boost: float = 0.12,
    noise_penalty: float = 0.40,
    company_penalty: float = 0.50,
) -> List[Dict[str, Any]]:
    if not chunks or not is_export_incentives_question(question):
        return chunks

    adjusted: List[Dict[str, Any]] = []
    for chunk in chunks:
        c = dict(chunk)
        score = float(c.get("rerank_score") or c.get("final_score") or 0.0)
        text = _chunk_text_blob(c)
        if is_company_specific_export_exoneration(text):
            score -= company_penalty
        elif chunk_mentions_strong_export_incentives(text):
            score += strong_boost
        elif chunk_mentions_export_incentives(text):
            score += boost
        elif chunk_mentions_export_vocabulary(text):
            score += weak_boost
        elif is_export_incentives_noise(text, question=question):
            score -= noise_penalty
        c["rerank_score"] = round(max(0.0, score), 4)
        adjusted.append(c)

    adjusted.sort(key=lambda x: float(x.get("rerank_score") or 0.0), reverse=True)
    return adjusted


__all__ = [
    "apply_export_incentives_rerank_adjustment",
    "chunk_mentions_export_incentives",
    "chunk_mentions_export_vocabulary",
    "chunk_mentions_strong_export_incentives",
    "export_incentives_embedding_bits",
    "export_incentives_rerank_query",
    "export_incentives_retrieval_keywords",
    "export_incentives_sub_queries",
    "export_priority_sub_queries",
    "filter_export_incentive_chunks",
    "is_company_specific_export_exoneration",
    "is_export_incentives_noise",
    "is_export_incentives_question",
    "supplement_export_incentive_candidates",
]
