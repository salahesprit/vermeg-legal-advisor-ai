#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tag_utils.py
============
Façade retrieval + compatibilité : délègue à ``indexing.legal_taxonomy`` pour
la taxonomie unifiée (Phase 3) tout en conservant l'API historique.

- Indexation : ``extract_chunk_tags`` / ``extract_article_tags`` (via payload_builder)
- Requête : ``detect_tags_in_query``, ``expand_query``
- Filtre Qdrant : ``resolve_filter_tag_values`` (index legacy + nouveau)
"""

from __future__ import annotations

import difflib
import re
from typing import Dict, List, Set

from indexing.legal_taxonomy import (
    BANNED_TAGS,
    LEGACY_TAG_ALIASES,
    TAG_EXPANSIONS,
    TAG_FUZZY_KEYWORDS,
    UNIFIED_TAG_PATTERNS,
    extract_article_tags,
    extract_chunk_tags,
    extract_unified_tags,
    normalize_unified_tag,
    resolve_filter_tag_values,
)

# Rétrocompatibilité — anciens noms de constantes (lecture seule).
TAG_KEYWORDS: Dict[str, str] = {pattern: tag for pattern, tag in UNIFIED_TAG_PATTERNS}
MAX_TAGS = 3
FUZZY_MIN_RATIO = 0.82

_WORD_RE = re.compile(r"[a-zà-ÿ0-9]+", re.IGNORECASE)

_STOPWORDS_FR: Set[str] = {
    "les", "des", "une", "un", "pour", "dans", "avec", "sur", "est",
    "sont", "qui", "que", "cette", "ces", "par", "aux", "son", "sa",
    "ses", "mon", "ma", "mes", "ton", "ta", "tes", "leur", "leurs",
    "quel", "quelle", "quels", "quelles", "comment", "quand", "elle",
    "il", "ils", "elles", "nous", "vous", "tout", "tous", "toute",
    "toutes", "peut", "être", "avoir", "fait",
}

# Alias historique — tags « larges » remplacés en indexation (Phase 4).
BROAD_BODY_TAGS: Set[str] = BANNED_TAGS


def _strip_accents(s: str) -> str:
    table = str.maketrans("àâäéèêëîïôöùûüçÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ", "aaaeeeeiioouuucAAAEEEEIIOOUUUC")
    return s.translate(table)


def _to_whole_word_pattern(pattern: str) -> str:
    if r"\b" in pattern:
        return pattern
    return rf"\b(?:{pattern})\b"


def extract_tags(text: str) -> List[str]:
    """Extraction unifiée (remplace l'ancienne logique regex LF)."""
    return extract_unified_tags(text)


def extract_tags_for_article(theme: str, body: str) -> List[str]:
    """DEPRECATED pour l'indexation chunk — utiliser ``extract_article_tags`` + ``extract_chunk_tags``.

    Conservé pour compatibilité scripts legacy ; retourne les tags article agrégés.
    """
    return extract_article_tags(theme, body)


def detect_tags_in_query(question: str, max_tags: int = MAX_TAGS, use_fuzzy: bool = True) -> List[str]:
    """Détecte les tags unifiés dans une requête utilisateur."""
    best_len_by_tag: Dict[str, int] = {}

    for pattern, tag in UNIFIED_TAG_PATTERNS:
        if tag in BANNED_TAGS:
            continue
        safe_pattern = _to_whole_word_pattern(pattern)
        match = re.search(safe_pattern, question, re.IGNORECASE)
        if match:
            length = len(match.group())
            if length > best_len_by_tag.get(tag, 0):
                best_len_by_tag[tag] = length

    if use_fuzzy:
        normalized_tokens = [
            _strip_accents(tok.lower()) for tok in _WORD_RE.findall(question)
        ]
        for tag, keywords in TAG_FUZZY_KEYWORDS.items():
            if tag in best_len_by_tag:
                continue
            normalized_keywords = [_strip_accents(k.lower()) for k in keywords]
            for token in normalized_tokens:
                if len(token) < 4:
                    continue
                close = difflib.get_close_matches(
                    token, normalized_keywords, n=1, cutoff=FUZZY_MIN_RATIO
                )
                if close:
                    best_len_by_tag[tag] = max(best_len_by_tag.get(tag, 0), len(token))
                    break

    sorted_tags = sorted(best_len_by_tag.items(), key=lambda kv: kv[1], reverse=True)
    return [tag for tag, _ in sorted_tags[:max_tags]]


def expand_query(question: str, detected_tags: List[str]) -> str:
    if not detected_tags:
        return question
    expansions = [TAG_EXPANSIONS[tag] for tag in detected_tags if tag in TAG_EXPANSIONS]
    if not expansions:
        return question
    return f"{question} {' '.join(expansions)}"


def keyword_overlap_ratio(question: str, chunk_text: str) -> float:
    q_tokens = {
        _strip_accents(t.lower()) for t in _WORD_RE.findall(question)
        if len(t) >= 3 and t.lower() not in _STOPWORDS_FR
    }
    if not q_tokens:
        return 0.0
    c_tokens = {_strip_accents(t.lower()) for t in _WORD_RE.findall(chunk_text or "")}
    if not c_tokens:
        return 0.0
    overlap = q_tokens & c_tokens
    return len(overlap) / len(q_tokens)


def metadata_match_ratio(article_tags: List[str], detected_tags: List[str]) -> float:
    if not detected_tags:
        return 0.0
    detected_set = {normalize_unified_tag(t) for t in detected_tags}
    article_set = {normalize_unified_tag(t) for t in (article_tags or [])}
    overlap = detected_set & article_set
    return len(overlap) / len(detected_set)


__all__ = [
    "BROAD_BODY_TAGS",
    "LEGACY_TAG_ALIASES",
    "TAG_EXPANSIONS",
    "TAG_FUZZY_KEYWORDS",
    "TAG_KEYWORDS",
    "MAX_TAGS",
    "_STOPWORDS_FR",
    "_WORD_RE",
    "_strip_accents",
    "detect_tags_in_query",
    "expand_query",
    "extract_article_tags",
    "extract_chunk_tags",
    "extract_tags",
    "extract_tags_for_article",
    "keyword_overlap_ratio",
    "metadata_match_ratio",
    "normalize_unified_tag",
    "resolve_filter_tag_values",
]
