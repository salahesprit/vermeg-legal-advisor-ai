#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Indexation du Code des sociétés commerciales tunisien dans Qdrant.

Pipeline aligné sur ``index_exchange.py`` / ``index_all.py`` :
PDF → articles structurés (Livre/Titre/Chapitre/Section/Article)
    → 1 article = 1 chunk → embeddings BGE-M3 + BM25 → collection ``company_code``.

Usage :
    python index_company_code.py
    python index_company_code.py --pdf tn042fr.pdf
    python index_company_code.py --recreate
    python index_company_code.py --force
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from index_all import (
    ANNEXE_RE,
    EMBEDDING_MODEL_NAME,
    UPSERT_BATCH_SIZE,
    _LEGAL_METADATA_INDEXES,
    check_article_sequence,
    clean_text,
    ensure_collection,
    ensure_payload_indexes,
    extract_full_text,
    extract_references,
    finance_strip_non_content_paragraphs,
    generate_summary,
    get_qdrant_client,
    index_payloads,
    normalize_article_label,
)
from indexing.payload_builder import (
    finalize_chunk_payload,
    make_point_key,
)
from tag_utils import extract_article_tags, extract_chunk_tags

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------
COMPANY_CODE_COLLECTION = "company_code"
COMPANY_CODE_DOCUMENT_TYPE = "code_societes"
COMPANY_CODE_LAW_NAME = "Code des sociétés commerciales"
COMPANY_CODE_DOMAIN = "company"
COMPANY_CODE_CATEGORY = "company_law"
COMPANY_CODE_DEFAULT_PDF = "tn042fr.pdf"
COMPANY_CODE_LAW_NUMBER = "2000-93"
COMPANY_CODE_YEAR = 2000

ARTICLE_SUFFIX = r"(?:bis|ter|quater|quinquies|sexies|septies|octies|nouveau|\(\d+\))?"
COMPANY_ARTICLE_START_RE = re.compile(
    r"(?:^|\n)\s*"
    rf"(Article\s+premier|Article\s+\d+(?:\s*{ARTICLE_SUFFIX})?|Art\.?\s*\d+(?:\s*{ARTICLE_SUFFIX})?)"
    r"\s*(?:[\-–—:\.]|\s|$)",
    re.IGNORECASE,
)

# Livre / Titre / Chapitre / Section — y compris « Livre Premier », « Titre - II - »
COMPANY_HEADING_RE = re.compile(
    r"(?:^|\n)\s*"
    r"(LIVRE|TITRE|CHAPITRE|SECTION)\s+"
    r"([^\n]{1,120})",
    re.IGNORECASE,
)

SOMMAIRE_RE = re.compile(
    r"(?:^|\n)\s*(?:SOMMAIRE|TABLE\s+DES\s+MATI[ÈE]RES)\b[\s\S]*?"
    r"(?=\n\s*(?:LIVRE|TITRE|CHAPITRE|SECTION|Article)\s)",
    re.IGNORECASE,
)

_SOFT_HYPHEN_RE = re.compile(r"[\u00ad\xad]")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")

# -----------------------------------------------------------------------------
# Tags / mots-clés sociétés commerciales
# -----------------------------------------------------------------------------
_COMPANY_TAG_PATTERNS: List[Tuple[str, str]] = [
    (r"\bS\.?\s*A\.?\s*R\.?\s*L\.?\b|\bsoci[ée]t[ée]\s+[àa]\s+responsabilit[ée]\s+limit[ée]e\b", "SARL"),
    (r"\bS\.?\s*U\.?\s*A\.?\s*R\.?\s*L\.?\b|\bsoci[ée]t[ée]\s+unipersonnelle\b", "SUARL"),
    (r"\bS\.?\s*A\.?\b(?!\s*R)|\bsoci[ée]t[ée]\s+anonyme\b", "SA"),
    (r"\bS\.?\s*N\.?\s*C\.?\b|\bsoci[ée]t[ée]\s+en\s+nom\s+collectif\b", "SNC"),
    (r"\bS\.?\s*C\.?\s*S\.?\b|\bsoci[ée]t[ée]\s+en\s+commandite\s+simple\b", "SCS"),
    (r"\bS\.?\s*C\.?\s*A\.?\b|\bsoci[ée]t[ée]\s+en\s+commandite\s+par\s+actions\b", "SCA"),
    (r"\bconstitution\b|\bconstitu[ée]e?\b|\bactes?\s+constitutif", "constitution"),
    (r"\bcr[ée]ation\s+(?:d['']une\s+)?soci[ée]t[ée]\b|\bcr[ée]er\s+(?:une\s+)?soci[ée]t[ée]\b", "creation_societe"),
    (r"\bcapital\s+social\b|\baugmentation\s+(?:du\s+)?capital\b|\br[ée]duction\s+(?:du\s+)?capital\b", "capital"),
    (r"\baugmentation\s+(?:du\s+)?capital\b", "augmentation_capital"),
    (r"\br[ée]duction\s+(?:du\s+)?capital\b", "reduction_capital"),
    (r"\bassembl[ée]e\s+g[ée]n[ée]rale\b|\bassembl[ée]e\s+constitutive\b", "assemblee_generale"),
    (r"\bg[ée]rance\b|\bg[ée]rant(?:e)?s?\b", "gerance"),
    (r"\badministrateur(?:s)?\b|\bconseil\s+d['']administration\b", "administrateur"),
    (r"\bcommissaire(?:s)?\s+aux\s+comptes\b", "commissaire_aux_comptes"),
    (r"\bfusion\b", "fusion"),
    (r"\bscission\b", "scission"),
    (r"\bliquidation\b|\bliquidateur\b", "liquidation"),
    (r"\bdissolution\b", "dissolution"),
    (r"\bimmatriculation\b|\bimmatricul", "immatriculation"),
    (r"\bregistre\s+(?:du\s+|de\s+)?commerce\b", "registre_de_commerce"),
    (r"\bcession\s+(?:de\s+)?parts?\b|\bparts?\s+sociales?\b", "cession_parts"),
    (r"\bactions?\b|\bactionnaires?\b", "actions"),
    (r"\bassoci[ée]s?\b", "associes"),
    (r"\bstatuts?\b", "statuts"),
    (r"\bpublicit[ée]\s+l[ée]gale\b|\bJournal\s+Officiel\b", "publicite_legale"),
    (r"\bresponsabilit[ée]\b", "responsabilite"),
    (r"\btransformation\b", "transformation"),
    (r"\bfiliale(?:s)?\b", "filiale"),
    (r"\bholding\b", "holding"),
    (r"\bformalit[ée]s?\b|\bd[ée]p[ôo]t\b|\bd[ée]poser\b", "formalites"),
    (r"\bproc[ée]dure\b|\bd[ée]marches?\b", "procedure"),
    (r"\bpersonne\s+morale\b", "personne_morale"),
    (r"\bsouscription\b|\bsouscripteurs?\b|\blib[ée]ration\b", "souscription"),
    (r"\bsi[èe]ge\s+social\b", "siege_social"),
    (r"\bapport(?:s)?\s+en\s+nature\b|\bapport(?:s)?\s+en\s+num[ée]raire\b", "apports"),
]

_COMPANY_TYPE_PATTERNS: List[Tuple[str, str]] = [
    (r"\bS\.?\s*U\.?\s*A\.?\s*R\.?\s*L\.?\b|\bsoci[ée]t[ée]\s+unipersonnelle\b", "SUARL"),
    (r"\bS\.?\s*A\.?\s*R\.?\s*L\.?\b|\bsoci[ée]t[ée]\s+[àa]\s+responsabilit[ée]\s+limit[ée]e\b", "SARL"),
    (r"\bS\.?\s*C\.?\s*A\.?\b|\bsoci[ée]t[ée]\s+en\s+commandite\s+par\s+actions\b", "SCA"),
    (r"\bS\.?\s*C\.?\s*S\.?\b|\bsoci[ée]t[ée]\s+en\s+commandite\s+simple\b", "SCS"),
    (r"\bS\.?\s*N\.?\s*C\.?\b|\bsoci[ée]t[ée]\s+en\s+nom\s+collectif\b", "SNC"),
    (r"\bsoci[ée]t[ée]\s+anonyme\b|\bS\.?\s*A\.?\b(?!\s*R)", "SA"),
]

_PERSON_PATTERNS: List[Tuple[str, str]] = [
    (r"\bg[ée]rant(?:e)?s?\b", "gerant"),
    (r"\badministrateur(?:s)?\b", "administrateur"),
    (r"\bpr[ée]sident(?:e)?\s+(?:directeur\s+g[ée]n[ée]ral|du\s+conseil)\b", "president"),
    (r"\bdirecteur(?:s)?\s+g[ée]n[ée]ral(?:aux)?\b", "directeur_general"),
    (r"\bcommissaire(?:s)?\s+aux\s+comptes\b", "commissaire_aux_comptes"),
    (r"\bliquidateur(?:s)?\b", "liquidateur"),
    (r"\bfondateur(?:s)?\b", "fondateur"),
    (r"\bassoci[ée]s?\b", "associe"),
    (r"\bactionnaire(?:s)?\b", "actionnaire"),
    (r"\brepr[ée]sentant(?:e)?s?\s+l[ée]gal(?:aux)?\b", "representant_legal"),
]

_ENTITY_PATTERNS: List[Tuple[str, str]] = [
    (r"\bregistre\s+(?:du\s+|de\s+)?commerce\b", "registre_de_commerce"),
    (r"\btribunal\b|\bjuge\s+des\s+r[ée]f[ée]r[ée]s\b", "tribunal"),
    (r"\breceveur\s+de\s+l['']enregistrement\b", "receveur_enregistrement"),
    (r"\bJournal\s+Officiel\b", "journal_officiel"),
    (r"\bbanque\b|\b[ée]tablissement\s+d[ée]positaire\b", "etablissement_depositaire"),
    (r"\bsoci[ée]t[ée]\s+commerciale\b|\bpersonne\s+morale\b", "societe_commerciale"),
]

_PROCEDURE_TYPE_PATTERNS: List[Tuple[str, str]] = [
    (r"\bconstitution\b|\bconstitu[ée]e?\b|\bactes?\s+constitutif|\bfondation\s+de\s+la\s+soci[ée]t[ée]\b", "constitution"),
    (r"\bimmatriculation\b|\bimmatricul", "immatriculation"),
    (r"\bdissolution\b", "dissolution"),
    (r"\bliquidation\b", "liquidation"),
    (r"\bfusion\b", "fusion"),
    (r"\bscission\b", "scission"),
    (r"\btransformation\b", "transformation"),
    (r"\baugmentation\s+(?:du\s+)?capital\b", "augmentation_capital"),
    (r"\br[ée]duction\s+(?:du\s+)?capital\b", "reduction_capital"),
    (r"\bcession\s+(?:de\s+)?parts?\b|\bcession\s+d['']actions?\b", "cession"),
    (r"\bpublicit[ée]\b|\bpublication\b", "publicite"),
    (r"\bd[ée]p[ôo]t\b|\bd[ée]poser\b|\bd[ée]pos[ée]e?\b", "depot"),
    (r"\bassembl[ée]e\b|\bconvocation\b", "assemblee"),
]

_ADMIN_ACTION_PATTERNS: List[Tuple[str, str]] = [
    (r"\bd[ée]pos(?:er|e|é|ée|és)\b|\bd[ée]p[ôo]t\b", "deposer"),
    (r"\bimmatricul(?:er|e|ée|és)\b|\bimmatriculation\b", "immatriculer"),
    (r"\bpublier\b|\bpublication\b", "publier"),
    (r"\bd[ée]clar(?:er|e|ée)\b|\bd[ée]claration\b", "declarer"),
    (r"\bconviquer\b|\bconvocation\b", "convoquer"),
    (r"\bnotifier\b|\bnotification\b", "notifier"),
    (r"\binscrire\b|\binscription\b", "inscrire"),
    (r"\bapprouver\b|\bapprobation\b", "approuver"),
    (r"\bd[ée]signer\b|\bnommer\b|\bnomination\b", "designer"),
    (r"\btransmettre\b|\bfournir\b", "transmettre"),
]

_AUTHORITY_PATTERNS: List[Tuple[str, str]] = [
    (r"\bregistre\s+(?:du\s+|de\s+)?commerce\b", "registre de commerce"),
    (r"\breceveur\s+de\s+l['']enregistrement\b", "receveur de l'enregistrement"),
    (r"\btribunal\b", "tribunal"),
    (r"\bjuge\s+des\s+r[ée]f[ée]r[ée]s\b", "juge des référés"),
    (r"\bJournal\s+Officiel\b", "Journal Officiel"),
]

_DOCUMENT_PATTERNS: List[Tuple[str, str]] = [
    (r"\bstatuts?\b|\bactes?\s+constitutif\b", "statuts"),
    (r"\bbulletins?\s+de\s+souscription\b", "bulletins de souscription"),
    (r"\bliste\s+des\s+souscripteurs\b", "liste des souscripteurs"),
    (r"\bcertificat\s+(?:de\s+)?(?:l[''])?[ée]tablissement\s+d[ée]positaire\b", "certificat de dépôt"),
    (r"\bd[ée]claration\b", "declaration"),
    (r"[ée]tat\s+des\s+versements\b", "etat des versements"),
    (r"\bpi[èe]ces?\b|\bjustificatifs?\b|\bdocuments?\b", "pieces justificatives"),
]

_DEADLINE_RE = re.compile(
    r"(?:dans\s+(?:un\s+)?d[ée]lai\s+d['']?(?:un|une|\d+)\s+"
    r"(?:jour|jours|mois|an|ans|semaine|semaines)"
    r"|au\s+plus\s+tard\s+[^.…]{5,80}"
    r"|dans\s+les\s+\d+\s+(?:jours?|mois))",
    re.IGNORECASE,
)

_CONDITION_RE = re.compile(
    r"(?:sous\s+r[ée]serve\s+de\s+[^.…]{5,120}"
    r"|[àa]\s+condition\s+(?:que|de)\s+[^.…]{5,120}"
    r"|pourvu\s+que\s+[^.…]{5,120}"
    r"|sauf\s+[^.…]{5,80})",
    re.IGNORECASE,
)

_KEYWORD_STOPWORDS = {
    "les", "des", "une", "un", "pour", "dans", "avec", "sur", "est", "sont", "qui", "que",
    "cette", "ces", "par", "aux", "son", "sa", "ses", "leur", "leurs", "dudit", "dite",
    "ladite", "present", "presente", "article", "articles", "code", "societe", "societes",
    "tunisie", "tunisien", "tunisienne", "peut", "doit", "etre", "avoir", "selon",
}


# -----------------------------------------------------------------------------
# Nettoyage
# -----------------------------------------------------------------------------
def clean_company_text(text: str) -> str:
    """Nettoyage spécifique Code des sociétés (sommaire, soft hyphens, etc.)."""
    cleaned = clean_text(text or "")
    cleaned = _SOFT_HYPHEN_RE.sub("", cleaned)
    cleaned = SOMMAIRE_RE.sub("\n", cleaned)
    cleaned = cleaned.replace("­", "")  # soft hyphen OCR
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    cleaned = _MULTI_BLANK_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _first_match(patterns: Sequence[Tuple[str, str]], text: str) -> Optional[str]:
    for pattern, label in patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return label
    return None


def _all_matches(patterns: Sequence[Tuple[str, str]], text: str) -> List[str]:
    found: List[str] = []
    seen: Set[str] = set()
    for pattern, label in patterns:
        if re.search(pattern, text, re.IGNORECASE) and label not in seen:
            seen.add(label)
            found.append(label)
    return found


def format_heading(level: str, label: str) -> str:
    label = re.sub(r"\s+", " ", (label or "").strip(" -–—\t")).strip()
    return f"{level.upper()} {label}".strip()


def extract_company_headings(text: str) -> List[Tuple[int, str, str]]:
    headings: List[Tuple[int, str, str]] = []
    for match in COMPANY_HEADING_RE.finditer(text):
        level = match.group(1).upper()
        label = re.sub(r"\s+", " ", match.group(2)).strip(" -–—\t")
        # Ignorer les faux positifs trop longs / bruités
        if len(label) > 80:
            label = label[:80].rsplit(" ", 1)[0]
        headings.append((match.start(), level, label))
    return headings


# -----------------------------------------------------------------------------
# Découpage structurel — 1 article = 1 chunk
# -----------------------------------------------------------------------------
def company_split_into_articles(text: str) -> List[Dict[str, Any]]:
    """Découpe Livre → Titre → Chapitre → Section → Article (jamais plusieurs articles)."""
    annexe_match = ANNEXE_RE.search(text)
    main_text = text[: annexe_match.start()] if annexe_match else text

    headings = extract_company_headings(main_text)
    matches = list(COMPANY_ARTICLE_START_RE.finditer(main_text))
    articles: List[Dict[str, Any]] = []

    current_book: Optional[str] = None
    current_title: Optional[str] = None
    current_chapter: Optional[str] = None
    current_section: Optional[str] = None
    heading_idx = 0

    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(main_text)
        article_label = match.group(1).strip()
        body = main_text[match.end():end].strip()

        while heading_idx < len(headings) and headings[heading_idx][0] < start:
            level, label = headings[heading_idx][1], headings[heading_idx][2]
            formatted = format_heading(level, label)
            if level == "LIVRE":
                current_book = formatted
                current_title = None
                current_chapter = None
                current_section = None
            elif level == "TITRE":
                current_title = formatted
                current_chapter = None
                current_section = None
            elif level == "CHAPITRE":
                current_chapter = formatted
                current_section = None
            elif level == "SECTION":
                current_section = formatted
            heading_idx += 1

        preceding_start = matches[index - 1].end() if index > 0 else 0
        preceding_text = main_text[preceding_start:start]
        theme_lines: List[str] = []
        for line in preceding_text.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(
                r"^(Page \d+|N[°o]\s?\d+|Journal Officiel|T[ée]l[ée]charg[ée])",
                stripped,
            ):
                continue
            if COMPANY_HEADING_RE.match("\n" + stripped) or re.match(
                r"^(LIVRE|TITRE|CHAPITRE|SECTION)\b", stripped, re.IGNORECASE
            ):
                continue
            theme_lines.append(stripped)

        theme = " ".join(theme_lines[-3:]) if theme_lines else ""
        body = finance_strip_non_content_paragraphs(body)
        if len(body) < 10:
            continue

        articles.append(
            {
                "article_label": normalize_article_label(article_label),
                "article_title": theme[:300],
                "theme": theme[:300],
                "body": body,
                "book": current_book,
                "title": current_title,
                "chapter": current_chapter,
                "section": current_section,
            }
        )

    return articles


def build_hierarchical_chunk_text(article: Dict[str, Any]) -> str:
    """Construit le texte indexé avec contexte hiérarchique + article + corps."""
    parts: List[str] = []
    for key in ("book", "title", "chapter", "section"):
        value = (article.get(key) or "").strip()
        if value:
            parts.append(value)
    label = format_article_field(article.get("article_label")) or article.get("article_label") or ""
    if label:
        parts.append(label)
    article_title = (article.get("article_title") or "").strip()
    if article_title and article_title.casefold() not in label.casefold():
        parts.append(article_title)
    parts.append("")
    parts.append((article.get("body") or "").strip())
    return "\n".join(parts).strip()


def format_article_field(article_label: Optional[str]) -> Optional[str]:
    if not article_label:
        return None
    label = article_label.strip()
    if label.lower().startswith("art."):
        num = re.search(r"(\d+)", label)
        if num:
            return f"Article {num.group(1)}"
    if label.lower().startswith("art "):
        return label.replace("Art ", "Article ", 1)
    return label


def article_key_from_label(article_label: Optional[str]) -> str:
    if not article_label:
        return "ART_UNKNOWN"
    if "premier" in article_label.lower():
        return "ART_1"
    num = re.search(r"(\d+)", article_label)
    suffix = ""
    suf = re.search(
        r"(bis|ter|quater|quinquies|sexies|septies|octies|nouveau)",
        article_label,
        re.I,
    )
    if suf:
        suffix = "_" + suf.group(1).upper()
    if num:
        return f"ART_{num.group(1)}{suffix}"
    return "ART_" + re.sub(r"[^\w]+", "_", article_label).upper()[:40]


# -----------------------------------------------------------------------------
# Enrichissement tags / procédures
# -----------------------------------------------------------------------------
def extract_company_tags(theme: str, body: str) -> List[str]:
    """Tags article (article_tags) + tags sociétés spécifiques."""
    base = extract_article_tags(theme, body)
    combined = f"{theme}\n{body}"
    found = list(base)
    seen = set(base)
    for pattern, tag in _COMPANY_TAG_PATTERNS:
        if re.search(pattern, combined, re.IGNORECASE) and tag not in seen:
            seen.add(tag)
            found.append(tag)
        if len(found) >= 16:
            break
    return found


def extract_company_chunk_tags(chunk_text: str) -> List[str]:
    base = extract_chunk_tags(chunk_text)
    found = list(base)
    seen = set(base)
    for pattern, tag in _COMPANY_TAG_PATTERNS:
        if re.search(pattern, chunk_text or "", re.IGNORECASE) and tag not in seen:
            seen.add(tag)
            found.append(tag)
        if len(found) >= 12:
            break
    return found


def extract_company_keywords(theme: str, body: str, tags: Sequence[str]) -> List[str]:
    keywords: List[str] = []
    seen: Set[str] = set()
    for tag in tags:
        readable = str(tag).replace("_", " ")
        if readable not in seen:
            seen.add(readable)
            keywords.append(readable)
    for pattern, keyword in _COMPANY_TAG_PATTERNS:
        if re.search(pattern, f"{theme} {body}", re.IGNORECASE) and keyword not in seen:
            seen.add(keyword)
            keywords.append(keyword)
        if len(keywords) >= 15:
            break
    for token in re.findall(r"[a-zàâäéèêëîïôöùûüç]{4,}", (body or "").lower()):
        plain = _normalize(token)
        if plain in _KEYWORD_STOPWORDS or plain in seen:
            continue
        if len(keywords) >= 15:
            break
        seen.add(plain)
        keywords.append(token)
    return keywords[:15]


def extract_procedure_fields(text: str, *, article_label: Optional[str] = None) -> Dict[str, Any]:
    """Enrichit les champs procéduraux si l'article décrit une démarche administrative."""
    blob = text or ""
    procedure_type = _first_match(_PROCEDURE_TYPE_PATTERNS, blob)
    administrative_action = _first_match(_ADMIN_ACTION_PATTERNS, blob)
    authority = _first_match(_AUTHORITY_PATTERNS, blob)
    required_document = _first_match(_DOCUMENT_PATTERNS, blob)

    deadline_match = _DEADLINE_RE.search(blob)
    deadline = re.sub(r"\s+", " ", deadline_match.group(0)).strip() if deadline_match else None

    condition_match = _CONDITION_RE.search(blob)
    condition = re.sub(r"\s+", " ", condition_match.group(0)).strip() if condition_match else None

    # Pas de procédure inventée : exiger un signal d'action OU un type de formalité
    is_procedure = bool(procedure_type or administrative_action)
    if not is_procedure:
        return {
            "procedure_type": None,
            "procedure_step": None,
            "administrative_action": None,
            "authority": None,
            "required_document": None,
            "deadline": None,
            "condition": None,
            "legal_basis": None,
        }

    step_bits: List[str] = []
    if administrative_action:
        step_bits.append(administrative_action)
    if required_document:
        step_bits.append(required_document)
    if authority:
        step_bits.append(f"auprès de {authority}")
    procedure_step = " ".join(step_bits).strip() or procedure_type

    legal_basis = None
    if article_label:
        legal_basis = f"{COMPANY_CODE_LAW_NAME} — {format_article_field(article_label) or article_label}"

    return {
        "procedure_type": procedure_type,
        "procedure_step": procedure_step,
        "administrative_action": administrative_action,
        "authority": authority,
        "required_document": required_document,
        "deadline": deadline,
        "condition": condition,
        "legal_basis": legal_basis,
    }


def detect_company_type(text: str) -> Optional[str]:
    return _first_match(_COMPANY_TYPE_PATTERNS, text or "")


def detect_legal_theme(article: Dict[str, Any]) -> str:
    parts = [
        article.get("book") or "",
        article.get("title") or "",
        article.get("chapter") or "",
        article.get("section") or "",
        article.get("theme") or "",
    ]
    theme = " > ".join(p for p in parts if p)
    return theme[:240]


# -----------------------------------------------------------------------------
# Payload Qdrant
# -----------------------------------------------------------------------------
def build_company_code_payloads_from_pdf(pdf_path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    source_file = pdf_path.name
    raw_text = extract_full_text(str(pdf_path))
    text = clean_company_text(raw_text)
    articles = company_split_into_articles(text)
    if articles:
        check_article_sequence(articles, source_file)

    payloads: List[Dict[str, Any]] = []
    for art_index, article in enumerate(articles, start=1):
        chunk_text = build_hierarchical_chunk_text(article)
        if len(chunk_text) < 20:
            continue

        article_label = article.get("article_label")
        article_key = article_key_from_label(article_label)
        article_tags = extract_company_tags(article.get("theme", ""), article.get("body", ""))
        chunk_tags = extract_company_chunk_tags(chunk_text)
        keywords = extract_company_keywords(article.get("theme", ""), article.get("body", ""), chunk_tags)
        persons = _all_matches(_PERSON_PATTERNS, chunk_text)
        entities = _all_matches(_ENTITY_PATTERNS, chunk_text)
        company_type = detect_company_type(
            " ".join(
                [
                    article.get("book") or "",
                    article.get("title") or "",
                    article.get("chapter") or "",
                    article.get("theme") or "",
                    article.get("body") or "",
                ]
            )
        )
        procedure = extract_procedure_fields(chunk_text, article_label=article_label)
        topics = list(
            dict.fromkeys(
                [
                    t
                    for t in (
                        company_type,
                        procedure.get("procedure_type"),
                        *(chunk_tags[:6]),
                    )
                    if t
                ]
            )
        )

        # Inclure l'ordre d'extraction pour éviter les collisions Art.1 (loi + code)
        point_key = make_point_key(
            "COMPANY_CODE",
            f"{article_key}_{art_index}",
            1,
            document_number=COMPANY_CODE_LAW_NUMBER,
        )

        # Raw facts only — tags / legal_domain / article type / text owned by finalize.
        raw: Dict[str, Any] = {
            "document_type": COMPANY_CODE_DOCUMENT_TYPE,
            "law_name": COMPANY_CODE_LAW_NAME,
            "law_title": COMPANY_CODE_LAW_NAME,
            "law_number": COMPANY_CODE_LAW_NUMBER,
            # hierarchical heading (Titre I, …) — not the law title
            "title": article.get("title"),
            "year": COMPANY_CODE_YEAR,
            "number": COMPANY_CODE_LAW_NUMBER,
            "article_label": article_label,
            "article_key": article_key,
            "article_title": article.get("article_title") or "",
            "book": article.get("book"),
            "chapter": article.get("chapter"),
            "section": article.get("section"),
            "topics": topics,
            "keywords": keywords,
            "persons": persons,
            "entities": entities,
            "legal_theme": detect_legal_theme(article),
            "company_type": company_type,
            "domain": COMPANY_CODE_DOMAIN,
            "category": COMPANY_CODE_CATEGORY,
            "summary": generate_summary(article.get("body") or chunk_text),
            "theme": article.get("theme", ""),
            "source_file": source_file,
            "references": extract_references(chunk_text),
            "chunk_index": 0,
            "chunk_total": 1,
            "word_count": len(chunk_text.split()),
            "chunk_length": len(chunk_text),
            "procedure_type": procedure.get("procedure_type"),
            "procedure_step": procedure.get("procedure_step"),
            "administrative_action": procedure.get("administrative_action"),
            "authority": procedure.get("authority"),
            "required_document": procedure.get("required_document"),
            "deadline": procedure.get("deadline"),
            "condition": procedure.get("condition"),
            "legal_basis": procedure.get("legal_basis"),
        }

        payloads.append(
            finalize_chunk_payload(
                raw,
                chunk_text=chunk_text,
                article_tags=article_tags,
                legal_domain=COMPANY_CODE_DOMAIN,
                point_key=point_key,
                title=COMPANY_CODE_LAW_NAME,
                collection=COMPANY_CODE_COLLECTION,
                apply_geography=False,
            )
        )

    log_info = {
        "title": COMPANY_CODE_LAW_NAME,
        "document_type": COMPANY_CODE_DOCUMENT_TYPE,
        "collection": COMPANY_CODE_COLLECTION,
        "source_file": source_file,
        "articles": len(articles),
        "chunks": len(payloads),
        "tokens_estimate": sum(int(p.get("word_count", 0)) for p in payloads),
        "year": COMPANY_CODE_YEAR,
        "number": COMPANY_CODE_LAW_NUMBER,
    }
    return payloads, log_info


_COMPANY_PAYLOAD_INDEXES = [
    ("document_type", qm.PayloadSchemaType.KEYWORD),
    ("domain", qm.PayloadSchemaType.KEYWORD),
    ("category", qm.PayloadSchemaType.KEYWORD),
    ("year", qm.PayloadSchemaType.INTEGER),
    ("number", qm.PayloadSchemaType.KEYWORD),
    ("source_file", qm.PayloadSchemaType.KEYWORD),
    ("article", qm.PayloadSchemaType.KEYWORD),
    ("article_key", qm.PayloadSchemaType.KEYWORD),
    ("book", qm.PayloadSchemaType.KEYWORD),
    ("chapter", qm.PayloadSchemaType.KEYWORD),
    ("section", qm.PayloadSchemaType.KEYWORD),
    ("tags", qm.PayloadSchemaType.KEYWORD),
    ("keywords", qm.PayloadSchemaType.KEYWORD),
    ("topics", qm.PayloadSchemaType.KEYWORD),
    ("company_type", qm.PayloadSchemaType.KEYWORD),
    ("procedure_type", qm.PayloadSchemaType.KEYWORD),
    ("administrative_action", qm.PayloadSchemaType.KEYWORD),
    ("authority", qm.PayloadSchemaType.KEYWORD),
    ("persons", qm.PayloadSchemaType.KEYWORD),
    ("entities", qm.PayloadSchemaType.KEYWORD),
    *_LEGAL_METADATA_INDEXES,
]


def ensure_company_code_collection(
    client: QdrantClient,
    collection_name: str = COMPANY_CODE_COLLECTION,
    recreate: bool = False,
) -> None:
    ensure_collection(
        client,
        collection_name,
        recreate,
        payload_indexes=_COMPANY_PAYLOAD_INDEXES,
        created_message="Collection '{collection}' créée (dense + bm25, distance Cosine).",
        existing_message="Collection '{collection}' déjà existante.",
    )
    ensure_payload_indexes(client, collection_name, _LEGAL_METADATA_INDEXES)


def collection_is_indexed(client: QdrantClient, collection_name: str) -> bool:
    if not client.collection_exists(collection_name):
        return False
    return client.count(collection_name).count > 0


def index_company_code(
    pdf: str = COMPANY_CODE_DEFAULT_PDF,
    recreate: bool = False,
    force: bool = False,
    collection: str = COMPANY_CODE_COLLECTION,
) -> None:
    pdf_path = Path(pdf)
    if not pdf_path.is_file():
        print(f"PDF introuvable : {pdf_path.resolve()}", file=sys.stderr)
        return

    client = get_qdrant_client()
    print(f"PDF        : {pdf_path.resolve()}")
    print(f"Collection : {collection}")
    print(f"Modèle     : {EMBEDDING_MODEL_NAME}")
    print(f"Document   : {COMPANY_CODE_LAW_NAME}\n")

    already = collection_is_indexed(client, collection)
    if already and not force and not recreate:
        count = client.count(collection).count
        print(f"Déjà indexé ({count} points). Utilisez --force ou --recreate.")
        return

    extract_start = time.perf_counter()
    try:
        payloads, log_info = build_company_code_payloads_from_pdf(pdf_path)
    except Exception as exc:
        print(f"Erreur extraction : {exc}", file=sys.stderr)
        return
    extract_time = time.perf_counter() - extract_start

    if not payloads:
        print("Aucun article extrait.")
        return

    ensure_company_code_collection(client, collection_name=collection, recreate=recreate or force)

    print(f"  Type           : {log_info['document_type']}")
    print(f"  Titre          : {log_info['title']}")
    print(f"  Articles       : {log_info['articles']}")
    print(f"  Chunks         : {log_info['chunks']}")
    print(f"  Tokens (est.)  : {log_info['tokens_estimate']}")
    print(f"  Extraction     : {extract_time:.1f}s")

    embed_start = time.perf_counter()
    indexed = index_payloads(client, payloads, collection, batch_size=UPSERT_BATCH_SIZE)
    index_time = time.perf_counter() - embed_start
    total = client.count(collection).count

    print(f"  Embedding+index: {index_time:.1f}s")
    print(f"\nTerminé. {indexed} chunk(s) indexé(s). Collection '{collection}' : {total} point(s).")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexe le Code des sociétés commerciales tunisien dans Qdrant.",
    )
    parser.add_argument(
        "--pdf",
        default=COMPANY_CODE_DEFAULT_PDF,
        help=f"PDF source (défaut : {COMPANY_CODE_DEFAULT_PDF})",
    )
    parser.add_argument("--recreate", action="store_true", help="Recréer la collection avant indexation")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Réindexer même si la collection existe déjà",
    )
    parser.add_argument(
        "--collection",
        default=COMPANY_CODE_COLLECTION,
        help=f"Nom de collection Qdrant (défaut : {COMPANY_CODE_COLLECTION})",
    )
    args = parser.parse_args()
    index_company_code(
        pdf=args.pdf,
        recreate=args.recreate,
        force=args.force,
        collection=args.collection,
    )


if __name__ == "__main__":
    main()
