"""Retrieval ciblé — zones / primes de développement régional."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List

_REGIONAL_DEV_RE = re.compile(
    r"(?:"
    r"zone(?:s)?\s+de\s+d[ée]veloppement\s+r[ée]gional|"
    r"d[ée]veloppement\s+r[ée]gional|"
    r"prime(?:s)?\s+de\s+d[ée]veloppement\s+r[ée]gional|"
    r"r[ée]gion(?:s)?\s+(?:prioritaire|de\s+d[ée]veloppement)|"
    r"\bzdr\b"
    r")",
    re.I,
)

_CIVIL_SERVANT_ZDR_NOISE_RE = re.compile(
    r"(?:"
    r"fonctionnaires?|agents?\s+publics?|"
    r"retraites?|pensions?|"
    r"cong[ée]s?\s+(?:sans\s+salaire|administratif)?|"
    r"couverture\s+sociale|demi[- ]?salaire|"
    r"cotisation.{0,40}r[ée]gime\s+de\s+retraite"
    r")",
    re.I,
)

_INVESTMENT_CONTEXT_RE = re.compile(
    r"(?:"
    r"investissement|entreprise|implant[ée]e?s?|"
    r"prime(?:s)?|incitation(?:s)?|subvention(?:s)?|"
    r"projet|op[ée]ration.{0,20}investissement|"
    r"avantage.{0,30}fiscal|exon[ée]ration"
    r")",
    re.I,
)
_REGIONAL_CHUNK_RE = re.compile(
    r"(?:"
    r"prime\s+de\s+d[ée]veloppement\s+r[ée]gional|"
    r"zones?\s+(?:de\s+)?d[ée]veloppement\s+r[ée]gional|"
    r"d[ée]veloppement\s+r[ée]gional\s+prioritaire|"
    r"incitations?\s+financi[èe]res|"
    r"prime\s+d['']?augmentation\s+de\s+la\s+valeur\s+ajout[ée]e"
    r")",
    re.I,
)

_ABROGATION_RE = re.compile(
    r"\babrog[ée]|sont\s+abrog",
    re.I,
)

_REGIONAL_SUB_QUERIES: tuple[str, ...] = (
    "prime de développement régional loi investissement",
    "zones de développement régional avantages fiscaux",
    "décret 2017-389 incitations financières",
    "incitations financières loi investissement 2016",
    "avantages fiscaux zone développement régional",
    "prime augmentation valeur ajoutée loi investissement article 19",
    "entreprise industrielle zone développement régional incitations",
    "Loi de finances prime développement régional",
)

_REGIONAL_RETRIEVAL_KEYWORDS: tuple[str, ...] = (
    "prime de développement régional",
    "zones de développement régional",
    "développement régional",
    "incitations financières",
    "avantages fiscaux investissement",
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


def is_regional_development_question(question: str) -> bool:
    return bool(_REGIONAL_DEV_RE.search(_normalize(question)))


def is_zdr_civil_servant_noise(text: str) -> bool:
    """True si le texte évoque ZDR dans un contexte fonction publique / retraite, pas investissement."""
    blob = text or ""
    if not (
        _REGIONAL_CHUNK_RE.search(blob)
        or re.search(r"developpement\s+regional|zone\s+de\s+developpement", blob, re.I)
    ):
        return False
    if _CIVIL_SERVANT_ZDR_NOISE_RE.search(blob) and not _INVESTMENT_CONTEXT_RE.search(blob):
        return True
    return False


def filter_regional_investment_chunks(
    chunks: List[Dict[str, Any]],
    *,
    question: str,
) -> List[Dict[str, Any]]:
    """Écarte les chunks ZDR « fonctionnaires / retraite » hors-sujet investissement."""
    if not is_regional_development_question(question):
        return chunks
    kept: List[Dict[str, Any]] = []
    for chunk in chunks:
        text = " ".join(
            str(chunk.get(k) or "")
            for k in ("theme", "chunk_text", "full_article_text", "article_label")
        )
        if is_zdr_civil_servant_noise(text):
            continue
        kept.append(chunk)
    return kept or chunks


def chunk_mentions_regional_development(text: str) -> bool:
    return bool(_REGIONAL_CHUNK_RE.search(text or ""))


def article_mentions_regional_development(article: Dict[str, Any]) -> bool:
    theme = (article.get("theme") or "").strip()
    body = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
    combined = f"{theme}. {body}".strip()
    if chunk_mentions_regional_development(combined):
        return True
    tags = article.get("tags") or []
    return any("developpement_regional" in str(t) for t in tags)


def regional_development_sub_queries() -> List[str]:
    return list(_REGIONAL_SUB_QUERIES)


def regional_development_retrieval_keywords() -> List[str]:
    return list(_REGIONAL_RETRIEVAL_KEYWORDS)


def regional_development_embedding_bits(
    question: str,
    *,
    project_type: str | None = None,
) -> List[str]:
    bits = list(_REGIONAL_RETRIEVAL_KEYWORDS) + [
        "décret 2017-389",
        "loi investissement incitations",
    ]
    q_norm = _normalize(question)
    if project_type == "industry" or re.search(r"industriel|industrie|usine", q_norm):
        bits.append("entreprise industrielle investissement")
    if re.search(r"avantage|incitation|prime", q_norm):
        bits.append("avantages incitations primes investissement")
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


def regional_development_rerank_query(question: str) -> str:
    base = (question or "").strip()
    return (
        f"{base} prime de développement régional zones de développement régional "
        "avantages fiscaux incitations financières loi investissement décret 2017-389"
    ).strip()


def apply_regional_development_rerank_adjustment(
    chunks: List[Dict[str, Any]],
    *,
    question: str,
    boost: float = 0.22,
    abrogation_penalty: float = 0.35,
) -> List[Dict[str, Any]]:
    """Booste les chunks ZDR et pénalise les seuls textes d'abrogation."""
    if not chunks or not is_regional_development_question(question):
        return chunks

    adjusted: List[Dict[str, Any]] = []
    for chunk in chunks:
        c = dict(chunk)
        score = float(c.get("rerank_score") or c.get("final_score") or 0.0)
        text = " ".join(
            str(c.get(k) or "")
            for k in ("theme", "chunk_text", "article_label", "title")
        )
        if chunk_mentions_regional_development(text):
            score += boost
        elif is_zdr_civil_servant_noise(text):
            score -= abrogation_penalty + 0.15
        elif _ABROGATION_RE.search(text) and not chunk_mentions_regional_development(text):
            score -= abrogation_penalty
        c["rerank_score"] = round(max(0.0, score), 4)
        adjusted.append(c)

    adjusted.sort(key=lambda x: float(x.get("rerank_score") or 0.0), reverse=True)
    return adjusted


__all__ = [
    "apply_regional_development_rerank_adjustment",
    "article_mentions_regional_development",
    "chunk_mentions_regional_development",
    "filter_regional_investment_chunks",
    "is_regional_development_question",
    "is_zdr_civil_servant_noise",
    "regional_development_embedding_bits",
    "regional_development_rerank_query",
    "regional_development_retrieval_keywords",
    "regional_development_sub_queries",
]
