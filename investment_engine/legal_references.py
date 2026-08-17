"""Formatage des références juridiques affichées à l'utilisateur."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Literal, Optional

from investment_engine.llm_context import format_chunk_display_label

DocumentKind = Literal[
    "finance",
    "investment_law",
    "investment_decret",
    "exchange_code",
    "exchange_decree",
    "exchange_circular",
    "company_code",
    "other",
]

SourceDomain = Literal["finance", "investment", "exchange", "company"]

_INVESTMENT_COLLECTIONS = frozenset({"investment_law", "investment_decrets"})
_EXCHANGE_COLLECTIONS = frozenset({"exchange_code", "exchange_decree", "exchange_circular"})
_COMPANY_COLLECTIONS = frozenset({"company_code"})

# Lois et décrets d'investissement connus (corpus indexé)
_INVESTMENT_LAW_NUMBERS = frozenset({"2016-71"})
_INVESTMENT_DECRET_NUMBERS = frozenset({"2017-389", "2024-182"})
_EXCHANGE_DECRET_NUMBERS = frozenset({"77-608"})

_FINANCE_CITATION_RE = re.compile(
    r"loi de finances|\blf\s*20|finances?\s+20|portant loi de finances",
    re.I,
)
_EXCHANGE_CITATION_RE = re.compile(
    r"code des changes|circulaire\s+bct|\bbct\b|devise|d[ée]cret\s+d['']application",
    re.I,
)
_COMPANY_CITATION_RE = re.compile(
    r"code\s+des\s+soci[ée]t[ée]s|soci[ée]t[ée]s?\s+commerciales|"
    r"registre\s+(?:du\s+|de\s+)?commerce|\bSARL\b|\bSUARL\b",
    re.I,
)
_INVESTMENT_CITATION_RE = re.compile(
    r"investissement|"
    r"loi\s+d['']investissement|"
    r"loi\s+relative\s+[àa]\s+l['']investissement",
    re.I,
)
_LAW_NUMBER_RE = re.compile(r"loi\s+n[°.]?\s*(\d{2,4}-\d+)", re.I)
_DECRET_NUMBER_RE = re.compile(r"d[ée]cret\s+n[°.]?\s*(\d{2,4}-\d+)", re.I)


def _normalize_art_label(art: str) -> str:
    return art.replace("Art.", "art. ").replace("  ", " ").strip()


def _collection_name(article: Dict[str, Any]) -> str:
    return str(article.get("_collection") or article.get("collection") or "").lower()


def _document_kind(article: Dict[str, Any]) -> DocumentKind:
    coll = _collection_name(article)
    family = str(article.get("family") or "").lower()
    doc_type = str(article.get("document_type") or "").lower()

    if coll == "exchange_code" or doc_type == "exchange_code":
        return "exchange_code"
    if coll == "exchange_decree" or doc_type == "exchange_decree":
        return "exchange_decree"
    if coll == "exchange_circular" or doc_type == "exchange_circular":
        return "exchange_circular"
    if coll in _EXCHANGE_COLLECTIONS or article.get("domain") == "changes":
        if "circular" in doc_type or "circulaire" in str(article.get("title") or "").lower():
            return "exchange_circular"
        if "decret" in doc_type or "décret" in str(article.get("title") or "").lower():
            return "exchange_decree"
        return "exchange_code"

    if coll in _COMPANY_COLLECTIONS or doc_type in ("code_societes", "company_code"):
        return "company_code"
    if article.get("domain") == "company" or article.get("category") == "company_law":
        return "company_code"

    if coll in _INVESTMENT_COLLECTIONS or family == "investment":
        if coll == "investment_decrets" or article.get("document_number"):
            return "investment_decret"
        return "investment_law"

    if article.get("fiscal_year") is not None:
        return "finance"

    title = (article.get("law_title") or article.get("title") or "").lower()
    if "portant loi de finances" in title or title.startswith("loi de finances"):
        return "finance"

    if article.get("law_number") == "2016-71" or "investissement" in title:
        return "investment_law"

    if article.get("decret_number") or article.get("document_number"):
        return "investment_decret"

    if doc_type == "decret":
        return "investment_decret"

    return "other"


def document_kind_to_domain(kind: DocumentKind) -> Optional[SourceDomain]:
    """Mappe le type document indexé vers le domaine juridique affiché."""
    if kind == "finance":
        return "finance"
    if kind in ("investment_law", "investment_decret"):
        return "investment"
    if kind in ("exchange_code", "exchange_decree", "exchange_circular"):
        return "exchange"
    if kind == "company_code":
        return "company"
    return None


def citation_domain_from_article(article: Dict[str, Any]) -> Optional[SourceDomain]:
    """Domaine juridique à partir des métadonnées d'index (collection, document_type…)."""
    return document_kind_to_domain(_document_kind(article))


def classify_citation_domain(source: str) -> Optional[SourceDomain]:
    """Classifie une citation compacte (sortie de compact_source_citation)."""
    low = (source or "").casefold()
    if not low:
        return None

    if _FINANCE_CITATION_RE.search(low):
        return "finance"

    if _EXCHANGE_CITATION_RE.search(low):
        return "exchange"

    if _COMPANY_CITATION_RE.search(low):
        return "company"

    law_match = _LAW_NUMBER_RE.search(source or "")
    if law_match and law_match.group(1) in _INVESTMENT_LAW_NUMBERS:
        return "investment"

    decret_match = _DECRET_NUMBER_RE.search(source or "")
    if decret_match:
        decret_num = decret_match.group(1)
        if decret_num in _EXCHANGE_DECRET_NUMBERS:
            return "exchange"
        if decret_num in _INVESTMENT_DECRET_NUMBERS:
            return "investment"

    if _INVESTMENT_CITATION_RE.search(low):
        return "investment"

    return None


def article_reference(article: Dict[str, Any]) -> str:
    """Référence lisible — ne confond pas loi d'investissement et loi de finances."""
    art = str(article.get("article_label") or "").strip()
    art_short = _normalize_art_label(art) if art else ""
    kind = _document_kind(article)

    if kind == "finance":
        year = article.get("fiscal_year") or article.get("year")
        law_num = article.get("law_number")
        if year and art_short:
            if law_num:
                return f"Loi n°{law_num} portant loi de finances pour l'année {year}, {art_short}"
            return f"Loi de finances {year}, {art_short}"
        if law_num and art_short:
            return f"Loi n°{law_num}, {art_short}"

    if kind == "investment_law":
        law_num = article.get("law_number") or "2016-71"
        title = article.get("law_title") or "Loi relative à l'investissement"
        if art_short:
            return f"Loi n°{law_num} ({title}), {art_short}"
        return f"Loi n°{law_num} ({title})"

    if kind == "investment_decret":
        doc_num = article.get("document_number") or article.get("decret_number")
        doc_title = article.get("document_title") or article.get("title")
        if doc_num and art_short:
            return f"Décret n°{doc_num}, {art_short}"
        if doc_title and art_short:
            short = str(doc_title)[:55].rstrip()
            return f"{short}, {art_short}"
        if doc_num:
            return f"Décret n°{doc_num}"

    if kind == "exchange_code":
        if art_short:
            return f"Code des changes, {art_short}"
        return "Code des changes"

    if kind == "exchange_decree":
        number = article.get("number") or article.get("document_number")
        if number and art_short:
            return f"Décret d'application n°{number}, {art_short}"
        if art_short:
            return f"Décret d'application du Code des changes, {art_short}"
        return "Décret d'application du Code des changes"

    if kind == "exchange_circular":
        number = article.get("number") or ""
        if number and art_short:
            return f"Circulaire BCT n°{number}, {art_short}"
        if number:
            return f"Circulaire BCT n°{number}"
        title = article.get("title") or "Circulaire BCT"
        if art_short:
            return f"{title}, {art_short}"
        return str(title)

    if kind == "company_code":
        if art_short:
            return f"Code des sociétés commerciales, {art_short}"
        return "Code des sociétés commerciales"

    decret = article.get("decret_number")
    if decret and art_short:
        return f"Décret n°{decret}, {art_short}"

    label = format_chunk_display_label(article)
    if label and not label.startswith("LF"):
        return label.replace("Art", "art.")

    title = article.get("law_title") or article.get("title")
    if title and art_short:
        return f"{str(title)[:55].rstrip()}, {art_short}"

    return str(title or label or "Texte juridique")


def _art_suffix(article: Dict[str, Any]) -> str:
    art = str(article.get("article_label") or article.get("article") or "").strip()
    if not art:
        return ""
    return _normalize_art_label(art)


def compact_source_citation(article: Dict[str, Any]) -> str:
    """Citation compacte pour le bloc « Sources juridiques : »."""
    art_short = _art_suffix(article)
    kind = _document_kind(article)
    suffix = f" — {art_short}" if art_short else ""

    if kind == "finance":
        year = article.get("fiscal_year") or article.get("year")
        if year:
            return f"Loi de finances {year}{suffix}"
        law_num = article.get("law_number")
        if law_num:
            return f"Loi n°{law_num}{suffix}"
        return f"Loi de finances{suffix}".strip()

    if kind == "investment_law":
        law_num = article.get("law_number") or "2016-71"
        return f"Loi n°{law_num}{suffix}"

    if kind == "investment_decret":
        doc_num = article.get("document_number") or article.get("decret_number")
        if doc_num:
            return f"Décret n°{doc_num}{suffix}"
        return f"Décret d'application{suffix}".strip()

    if kind == "exchange_code":
        return f"Code des changes et du commerce extérieur{suffix}".strip()

    if kind == "exchange_decree":
        number = article.get("number") or article.get("document_number") or "77-608"
        return f"Décret n°{number}{suffix}"

    if kind == "exchange_circular":
        number = article.get("number") or ""
        if number:
            return f"Circulaire BCT n°{number}{suffix}"
        title = article.get("title") or "Circulaire BCT"
        return f"{title}{suffix}".strip()

    if kind == "company_code":
        return f"Code des sociétés commerciales{suffix}".strip()

    ref = article_reference(article)
    ref = re.sub(r",\s*art\.", " — art.", ref, flags=re.I)
    return ref


def collect_references_from_articles(articles: List[Dict[str, Any]], max_refs: int = 6) -> List[str]:
    """Liste ordonnée de références uniques."""
    refs: List[str] = []
    seen: set = set()
    for article in articles:
        ref = compact_source_citation(article)
        key = ref.casefold()
        if key and key not in seen:
            seen.add(key)
            refs.append(ref)
        if len(refs) >= max_refs:
            break
    return refs


def format_references_line(sources: List[str], max_refs: int = 6) -> str:
    """Bloc « Sources juridiques : » avec puces (format juriste)."""
    clean: List[str] = []
    seen: set = set()
    for src in sources:
        s = (src or "").strip()
        if not s:
            continue
        s = re.sub(
            r"Loi de finances 2016,\s*art\.\s*19",
            "Loi n°2016-71 (Loi de l'investissement), art. 19",
            s,
            flags=re.I,
        )
        key = s.casefold()
        if key in seen:
            continue
        seen.add(key)
        clean.append(s)
        if len(clean) >= max_refs:
            break
    if not clean:
        return ""
    return "Sources juridiques :\n" + "\n".join(f"• {ref}" for ref in clean)


_REF_MARKER_RE = re.compile(r"(?:sources\s+juridiques|références?\s+juridiques?|sources)\s*:", re.I)

# Faux positifs : loi d'investissement / décrets ≠ loi de finances
_FALSE_FINANCE_REF_RE = re.compile(
    r"Loi de finances (2016|2017),\s*art\.",
    re.I,
)


def _sanitize_sources(sources: List[str]) -> List[str]:
    """Retire les références « Loi de finances 2016/2017 » manifestement erronées."""
    out: List[str] = []
    for src in sources:
        if _FALSE_FINANCE_REF_RE.search(src):
            continue
        out.append(src)
    return out


def _strip_sources_block(text: str) -> str:
    """Retire un bloc « Sources juridiques » déjà présent dans la réponse LLM."""
    if not _REF_MARKER_RE.search(text):
        return text.strip()
    parts = re.split(
        r"(?im)^\s*(?:Sources juridiques|Sources|Références juridiques)\s*:",
        text,
        maxsplit=1,
    )
    return parts[0].strip()


def append_references(answer: str, sources: List[str], max_refs: int = 6) -> str:
    """Ajoute ou remplace le bloc Sources juridiques par les citations indexées."""
    text = (answer or "").strip()
    sources = _sanitize_sources(sources)
    if not text or not sources:
        return text

    text = _strip_sources_block(text)

    block = format_references_line(sources, max_refs=max_refs)
    if not block:
        return text
    return f"{text}\n\n{block}"
