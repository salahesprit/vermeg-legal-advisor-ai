"""Vocabulaire métier — export / commerce extérieur (synonymes tunisiens)."""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Sequence

# Synonymes usuels dans les lois de finances / investissement tunisiennes
EXPORT_TERMS: tuple[str, ...] = (
    "exportatrice",
    "exportateur",
    "exportatrices",
    "exportateurs",
    "totalement exportatrice",
    "totalement exportatrices",
    "entreprises exportatrices",
    "entreprises totalement exportatrices",
    "exportation",
    "exportations",
    "export",
    "commerce exterieur",
    "commerce exterieure",
    "commerce international",
    "marches etrangers",
    "marche etranger",
    "marches exterieurs",
    "vente a l etranger",
    "ventes a l etranger",
    "regime export",
    "regime fiscal export",
    "regime des exportations",
    "operations d exportation",
    "recettes d exportation",
)

# Termes forts — suffisent seuls pour qualifier un chunk « export incitations »
EXPORT_STRONG_TERMS: tuple[str, ...] = (
    "exportatrice",
    "exportateur",
    "exportatrices",
    "exportateurs",
    "totalement exportatrice",
    "totalement exportatrices",
    "entreprises exportatrices",
    "entreprises totalement exportatrices",
    "commerce exterieur",
    "commerce international",
    "regime export",
    "regime fiscal export",
)

_INCENTIVE_CONTEXT_RE = re.compile(
    r"(?:"
    r"incitation|avantage|prime|subvention|exoneration|abattement|"
    r"regime\s+fiscal|all[eè]gement\s+fiscal|benefice|beneficiaires?"
    r")",
    re.I,
)


def normalize_export_text(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


def _term_in_text(term: str, text: str) -> bool:
    norm_term = normalize_export_text(term)
    if norm_term == "export":
        return bool(re.search(r"\bexport\b", text))
    return norm_term in text


def text_mentions_export_vocabulary(
    text: str,
    *,
    terms: Sequence[str] = EXPORT_TERMS,
    require_incentive_context: bool = False,
) -> bool:
    """True si le texte contient un vocabulaire export (avec contexte incitation si demandé)."""
    blob = normalize_export_text(text)
    if not blob:
        return False

    for term in EXPORT_STRONG_TERMS:
        if term in terms and _term_in_text(term, blob):
            if require_incentive_context and not _INCENTIVE_CONTEXT_RE.search(blob):
                if not re.search(
                    r"exportatrice|exportateur|totalement\s+export|commerce\s+exterieur|regime\s+export",
                    blob,
                ):
                    continue
            return True

    for term in terms:
        if term in EXPORT_STRONG_TERMS:
            continue
        if not _term_in_text(term, blob):
            continue
        if require_incentive_context and not _INCENTIVE_CONTEXT_RE.search(blob):
            continue
        return True
    return False


def export_embedding_phrases() -> List[str]:
    extra = [
        "incitations exportation entreprises exportatrices",
        "avantages fiscaux commerce exterieur",
    ]
    return list(dict.fromkeys(list(EXPORT_TERMS[:12]) + extra))


def export_rerank_suffix() -> str:
    parts = list(EXPORT_TERMS[:10]) + [
        "incitations",
        "avantages fiscaux",
        "prime exoneration",
    ]
    return " ".join(parts)


# Mots-clés prioritaires pour compléter le pool multi-query (synonymes métier)
EXPORT_RETRIEVAL_KEYWORDS: tuple[str, ...] = (
    "exportatrice",
    "exportateur",
    "totalement exportatrice",
    "entreprises exportatrices",
    "entreprises totalement exportatrices",
    "commerce exterieur",
    "commerce international",
    "regime fiscal export",
    "avantages fiscaux export",
    "incitations exportation",
)


def export_retrieval_keywords() -> List[str]:
    return list(EXPORT_RETRIEVAL_KEYWORDS)


__all__ = [
    "EXPORT_RETRIEVAL_KEYWORDS",
    "EXPORT_STRONG_TERMS",
    "EXPORT_TERMS",
    "export_embedding_phrases",
    "export_rerank_suffix",
    "export_retrieval_keywords",
    "normalize_export_text",
    "text_mentions_export_vocabulary",
]
