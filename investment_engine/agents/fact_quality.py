"""Filtrage et enrichissement des faits juridiques avant KnowledgeGraph."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence

from investment_engine.domain_detection import LegalDomain

try:
    from investment_engine.agents.fact_classifier import (
        classify_fact,
        is_incomplete_fragment,
        question_asks_advantages,
        should_discard_fact,
    )
except ImportError:
    classify_fact = None  # type: ignore
    is_incomplete_fragment = None  # type: ignore
    question_asks_advantages = None  # type: ignore
    should_discard_fact = None  # type: ignore

try:
    from investment_engine.agents.legal_fact_parser import is_raw_fragment
except ImportError:
    is_raw_fragment = None  # type: ignore

MIN_WORDS = 6

# Libellés issus des tags / patterns canoniques — trop vagues pour l'utilisateur
GENERIC_TAG_LABELS = frozenset({
    "primes et aides",
    "dispositif de financement",
    "subvention mentionnee",
    "subvention mentionnée",
    "dispositif energie / environnement",
    "dispositif énergie / environnement",
    "energies renouvelables visees",
    "énergies renouvelables visées",
    "technologies photovoltaiques mentionnees",
    "technologies photovoltaïques mentionnées",
    "cadre investissement",
    "cadre loi d'investissement",
    "loi d'investissement applicable",
    "dispositif developpement regional",
    "dispositif développement régional",
    "avantage fiscal / exoneration",
    "avantage fiscal / exonération",
    "exoneration fiscale mentionnee",
    "exonération fiscale mentionnée",
    "abattement fiscal mentionné",
    "abattement fiscal mentionne",
    "plafond financier mentionné",
    "plafond financier mentionne",
    "zone de développement régional",
    "incitations entreprises exportatrices",
    "dispositions sous conditions (nonobstant)",
    "régime non-résident",
    "regime non-resident",
})

_TRUNCATED_ENDINGS = (
    "du", "de", "des", "d", "à", "a", "pour", "par", "en", "au", "aux",
    "le", "la", "les", "un", "une", "ou", "et",
)

_EXCHANGE_PRIORITY = re.compile(
    r"devise|convertible|domiciliation|rapatriement|export|commerce\s+exterieur|"
    r"compte\s+en\s+devises|recettes\s+en\s+devises|operations?\s+d['']export",
    re.I,
)

_SECTION_HEADER_RE = re.compile(
    r"^(?:TITRE|CHAPITRE|SECTION|LIVRE|PARTIE|REPRESSION|RÉPRESSION)\b",
    re.I,
)

_ALL_CAPS_TITLE_RE = re.compile(r"^[A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜŸÇ0-9\s\-–—/]{12,}$")


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().casefold()


def is_generic_tag(text: str) -> bool:
    norm = _normalize(text)
    if norm in GENERIC_TAG_LABELS:
        return True
    if "/" in norm and len(norm.split()) <= 5:
        return True
    if norm in {"cadre investissement", "primes et aides"}:
        return True
    return False


def is_section_header(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return True
    if _SECTION_HEADER_RE.search(raw):
        return True
    letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", raw)
    if letters and raw == raw.upper() and len(letters) >= 12:
        return True
    if _ALL_CAPS_TITLE_RE.match(raw) and not re.search(r"[.!?]", raw):
        return True
    return False


def is_truncated_sentence(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return True
    words = raw.split()
    if len(words) < 3:
        return True
    last = re.sub(r"[^\wàâäéèêëîïôöùûüÿç]", "", words[-1], flags=re.I).casefold()
    if last in _TRUNCATED_ENDINGS:
        return True
    if re.search(r"schéma de financement du\.?$|financement du\.?$", raw, re.I):
        return True
    if re.search(r"^prime de |^exonération |^exoneration ", raw, re.I) and len(words) >= 3:
        return False
    if raw.count(".") == 0 and raw.count("?") == 0 and raw.count("!") == 0 and len(words) < 5 and len(raw) < 28:
        return True
    return False


def is_exploitable_fact(
    text: str,
    *,
    domain: Optional[LegalDomain] = None,
    question: str = "",
    skip_question_filter: bool = False,
    is_canonical: bool = False,
) -> bool:
    """True si le texte peut être affiché comme fait juridique."""
    # Les labels canoniques sont toujours valides (proviennent de _CANONICAL_PATTERNS)
    if is_canonical:
        raw = (text or "").strip()
        if not raw or len(raw) < 10:
            return False
        # Les labels canoniques ne sont pas soumis aux autres filtres (is_generic_tag, is_incomplete_fragment, should_discard, etc.)
        return True
    
    raw = (text or "").strip()
    if not raw or len(raw) < 10:
        return False
    if is_generic_tag(raw):
        return False
    if is_section_header(raw):
        return False
    if is_incomplete_fragment is not None and is_incomplete_fragment(raw, is_canonical=is_canonical):
        return False
    if is_raw_fragment is not None and is_raw_fragment(raw):
        # Autoriser si un template métier peut reconstruire le fait
        try:
            from investment_engine.agents.legal_fact_parser import match_template
            if match_template(raw) is None:
                return False
        except ImportError:
            return False
    if is_truncated_sentence(raw):
        return False
    if not skip_question_filter and classify_fact is not None and should_discard_fact is not None:
        category = classify_fact(raw, question=question, domain=domain)
        if should_discard_fact(raw, question=question, category=category, domain=domain):
            return False
    if domain == "exchange" and question:
        q = _normalize(question)
        if re.search(r"exportatric|exportation|devise|domiciliation", q):
            if not _EXCHANGE_PRIORITY.search(raw) and is_section_header(raw):
                return False
    return True


def filter_exploitable_facts(
    items: Sequence[str],
    *,
    domain: Optional[LegalDomain] = None,
    question: str = "",
    skip_question_filter: bool = False,
) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for item in items:
        if not is_exploitable_fact(
            item, domain=domain, question=question, skip_question_filter=skip_question_filter,
        ):
            continue
        key = _normalize(item)
        if key in seen:
            continue
        seen.add(key)
        out.append(item.strip())
    return out


def score_exchange_relevance(text: str, question: str = "") -> int:
    score = 0
    if _EXCHANGE_PRIORITY.search(text or ""):
        score += 3
    if question and re.search(r"exportatric|exportation", _normalize(question)):
        if re.search(r"export|devise|domiciliation|rapatriement", text or "", re.I):
            score += 2
    if is_section_header(text):
        score -= 5
    if is_generic_tag(text):
        score -= 4
    if is_truncated_sentence(text):
        score -= 4
    word_count = len((text or "").split())
    if word_count >= 8:
        score += 1
    return score


def rank_exchange_facts(
    items: Sequence[str],
    question: str = "",
    *,
    skip_question_filter: bool = False,
) -> List[str]:
    ranked = sorted(
        ((score_exchange_relevance(item, question), item) for item in items),
        key=lambda pair: pair[0],
        reverse=True,
    )
    out: List[str] = []
    seen: set = set()
    for score, item in ranked:
        if score < 0:
            continue
        if not is_exploitable_fact(
            item, domain="exchange", question=question, skip_question_filter=skip_question_filter,
        ):
            continue
        key = _normalize(item)
        if key in seen:
            continue
        seen.add(key)
        out.append(item.strip())
    return out


def resolve_source_for_text(
    text: str,
    articles: Sequence[Dict[str, Any]],
    fallback_sources: Optional[Sequence[str]] = None,
    *,
    domain: Optional[LegalDomain] = None,
) -> List[str]:
    """Associe un fait à la citation de l'article le plus probable (filtrée par domaine)."""
    from investment_engine.legal_references import (
        citation_domain_from_article,
        compact_source_citation,
    )
    from investment_engine.agents.fact_dedupe import filter_sources_for_domain, source_belongs_to_domain

    needle = _normalize(text)
    if not needle:
        raw = list(fallback_sources or [])[:2]
        return filter_sources_for_domain(raw, domain) if domain else raw

    best_label = ""
    best_score = 0
    for article in articles or []:
        if domain:
            article_domain = citation_domain_from_article(article)
            if article_domain and article_domain != domain:
                continue
        label = compact_source_citation(article)
        if domain and label and not source_belongs_to_domain(label, domain):
            continue
        bundle = " ".join(
            str(article.get(k) or "")
            for k in ("theme", "chunk_text", "full_article_text", "title")
        )
        norm_bundle = _normalize(bundle)
        if not norm_bundle:
            continue
        score = 0
        if needle in norm_bundle:
            score += 3
        overlap = len(set(needle.split()) & set(norm_bundle.split()))
        score += min(overlap, 4)
        if score > best_score:
            best_score = score
            best_label = label

    if best_label:
        return [best_label]
    raw = list(fallback_sources or [])[:2]
    return filter_sources_for_domain(raw, domain) if domain else raw


def strip_sources_sections(text: str) -> str:
    """Retire toute section Sources déjà présente."""
    import re

    cleaned = (text or "").strip()
    patterns = [
        r"(?im)^#{1,3}\s*Sources(?:\s+principales)?\s*$[\s\S]*$",
        r"(?im)^\*\*Sources(?:\s+principales)?\*\*\s*$[\s\S]*$",
        r"(?im)^Sources\s+juridiques\s*:[\s\S]*$",
        r"(?im)^Sources\s+principales\s*:[\s\S]*$",
        r"(?im)^Sources\s*:\s*[\s\S]*$",
        r"(?im)^Sources\s*$[\s\S]*$",
    ]
    for pat in patterns:
        cleaned = re.sub(pat, "", cleaned).strip()
    return cleaned


_INCOMPLETE_SOURCE_RE = re.compile(
    r"^loi de finances 20\d?$|^lf\s*20\d?$|^art\.?\s*\d*$",
    re.I,
)


def normalize_sources(sources: Sequence[str]) -> List[str]:
    """Filtre les citations tronquées et supprime les doublons."""
    out: List[str] = []
    seen: set = set()
    for raw in sources or []:
        src = re.sub(r"\s+", " ", (raw or "").strip())
        if not src or len(src) < 12:
            continue
        if _INCOMPLETE_SOURCE_RE.match(src):
            continue
        key = _normalize(src)
        if key in seen:
            continue
        seen.add(key)
        out.append(src)
    return list(dict.fromkeys(out))
