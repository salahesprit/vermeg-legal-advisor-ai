"""Construction du passage cross-encoder reranker (A/B test réversible).

Ne modifie ni retrieval, ni embeddings, ni chunking — uniquement la
représentation textuelle envoyée au reranker BGE.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Dict, Optional, Set

# Défaut production — validation CHUNK_ONLY (réversible : remettre "FULL").
RERANK_PASSAGE_MODE = "CHUNK_ONLY"


class RerankPassageMode(str, Enum):
    FULL = "FULL"
    CHUNK_ONLY = "CHUNK_ONLY"
    TITLE_CHUNK = "TITLE_CHUNK"
    CLEAN_THEME_CHUNK = "CLEAN_THEME_CHUNK"


_PASSAGE_SEP = " | "

# Mots vides FR minimaux (déterministe, pas de LLM).
_STOPWORDS = frozenset(
    """
    les des du de la le et ou un une pour dans par au aux en ce cette ces
    qui que dont sur avec est sont être a au aux the and or of to in
    quels quelles quel quelle sont des aux par pour dans
    """.split()
)

# Vocabulaire métier PME / finance — compte comme lien lexical si présent
# dans la question ou le theme candidat.
_DOMAIN_TERMS = frozenset(
    """
    pme petites moyennes entreprises financement soutien crédit credit
    investissement exonération exoneration bonification garantie bfpme
    dispositif dispositifs appui inclusion restructuration regularisation
    régularisation dette intérêts interets promoteur promoteurs
    """.split()
)

# Préfixes / motifs de themes parasites (indexation : mesure voisine collée).
_PARASITE_PATTERNS = (
    re.compile(r"^modules\s+pour\s+syst[eè]mes\s+photovolta", re.I),
    re.compile(r"^demeurent\s+appliqu", re.I),
    re.compile(r"^est\s+remplac[eé]e\s+l['']expression", re.I),
    re.compile(r"^sont\s+ajout[eé]s\s+[àa]", re.I),
)


def _tokenize(text: str) -> Set[str]:
    return {
        t.lower()
        for t in re.findall(r"[\w']+", text or "", flags=re.UNICODE)
        if len(t) > 2 and t.lower() not in _STOPWORDS
    }


def _query_terms(question: str) -> Set[str]:
    terms = _tokenize(question)
    terms |= {t for t in terms if t in _DOMAIN_TERMS}
    # Toujours inclure les termes domaine présents dans la question normalisée.
    q_lower = (question or "").lower()
    for term in _DOMAIN_TERMS:
        if term in q_lower:
            terms.add(term)
    return terms


def _sentence_has_lexical_link(sentence: str, query_terms: Set[str]) -> bool:
    st = _tokenize(sentence)
    if not st:
        return False
    if st & query_terms:
        return True
    if st & _DOMAIN_TERMS and query_terms & _DOMAIN_TERMS:
        return True
    return False


def clean_theme_for_rerank(theme: str, question: str) -> str:
    """Nettoyage déterministe du theme avant concaténation au chunk.

    Règles :
    - supprimer phrases sans lien lexical avec la requête ;
    - supprimer préfixes parasites connus (photovoltaïque, formules marchés…) ;
    - rejeter theme entier si aucun token partagé avec la question ;
    - conserver phrases du theme partageant au moins un terme query/domaine.
    """
    raw = (theme or "").strip()
    if not raw:
        return ""

    query_terms = _query_terms(question)
    if not query_terms:
        return ""

    # Découpe en phrases (mesures LF souvent concaténées).
    sentences = [s.strip() for s in re.split(r"[.!?]+", raw) if s.strip()]
    if not sentences:
        return ""

    kept: list[str] = []
    for sentence in sentences:
        low = sentence.lower()
        if any(p.search(sentence) for p in _PARASITE_PATTERNS):
            # Garder seulement si la phrase contient quand même un lien lexical fort.
            if not _sentence_has_lexical_link(sentence, query_terms):
                continue
        if _sentence_has_lexical_link(sentence, query_terms):
            kept.append(sentence)

    if kept:
        return ". ".join(kept)

    # Theme entier : lien lexical global ?
    theme_tokens = _tokenize(raw)
    if theme_tokens & query_terms:
        return raw
    if theme_tokens & _DOMAIN_TERMS and query_terms & _DOMAIN_TERMS:
        return raw

    return ""


def build_rerank_passage(
    payload: Dict[str, Any],
    question: str,
    mode: Optional[RerankPassageMode | str] = None,
) -> str:
    """Construit le passage envoyé au cross-encoder reranker."""
    if mode is None:
        mode = RERANK_PASSAGE_MODE
    if isinstance(mode, str):
        mode = RerankPassageMode(mode)

    title = str(payload.get("title") or "").strip()
    number = str(payload.get("number") or "").strip()
    theme = str(payload.get("theme") or "").strip()
    article_label = str(
        payload.get("article_label") or payload.get("article") or ""
    ).strip()
    chunk = str(payload.get("chunk_text") or "").strip()

    if mode == RerankPassageMode.FULL:
        parts = [title, number, theme, article_label, chunk]
        return _PASSAGE_SEP.join(p for p in parts if p)

    if mode == RerankPassageMode.CHUNK_ONLY:
        return chunk

    if mode == RerankPassageMode.TITLE_CHUNK:
        parts = [title, chunk]
        return _PASSAGE_SEP.join(p for p in parts if p)

    if mode == RerankPassageMode.CLEAN_THEME_CHUNK:
        cleaned = clean_theme_for_rerank(theme, question)
        parts = [cleaned, chunk]
        return _PASSAGE_SEP.join(p for p in parts if p)

    raise ValueError(f"Mode de passage inconnu: {mode!r}")


__all__ = [
    "RERANK_PASSAGE_MODE",
    "RerankPassageMode",
    "build_rerank_passage",
    "clean_theme_for_rerank",
]
