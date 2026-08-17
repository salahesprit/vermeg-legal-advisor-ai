#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Indexation de la base juridique « droit des changes » tunisien dans Qdrant.

Parcourt automatiquement le dossier ``echange/`` (code, décret, circulaires BCT)
sans nom de fichier codé en dur.

Collections Qdrant :
- ``exchange_code``     → Code des changes (loi)
- ``exchange_decree``   → Décret d'application
- ``exchange_circular`` → Toutes les circulaires BCT (une seule collection)

Usage :
    python index_exchange.py
    python index_exchange.py --recreate
    python index_exchange.py --folder echange
    python index_exchange.py --force
    python index_exchange.py --pdf echange/circulaire/circulaire_2016_01.pdf
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from knowledge.exchange_topics import detect_chunk_topic
from index_all import (
    ANNEXE_RE,
    EMBEDDING_MODEL_NAME,
    HEADING_RE,
    UPSERT_BATCH_SIZE,
    _LEGAL_METADATA_INDEXES,
    check_article_sequence,
    clean_text,
    ensure_collection,
    ensure_payload_indexes,
    extract_full_text,
    extract_headings,
    extract_references,
    finance_split_into_paragraphs,
    finance_split_into_sentences,
    finance_strip_non_content_paragraphs,
    generate_summary,
    get_qdrant_client,
    index_payloads,
    normalize_article_label,
)
from indexing.payload_builder import (
    build_search_text,
    finalize_chunk_payload,
    make_point_key,
)
from tag_utils import extract_article_tags, extract_chunk_tags

# -----------------------------------------------------------------------------
# Configuration — une collection par type (+ une par circulaire)
# -----------------------------------------------------------------------------
EXCHANGE_CODE_COLLECTION = "exchange_code"
EXCHANGE_DECREE_COLLECTION = "exchange_decree"
EXCHANGE_CIRCULAR_COLLECTION = "exchange_circular"
EXCHANGE_DEFAULT_FOLDER = "echange"
EXCHANGE_DOMAIN = "changes"
EXCHANGE_CATEGORY = "exchange"

DOC_TYPE_CODE = "exchange_code"
DOC_TYPE_DECREE = "exchange_decree"
DOC_TYPE_CIRCULAR = "exchange_circular"

EXCHANGE_WORD_CHUNK_MIN = 300
EXCHANGE_WORD_CHUNK_MAX = 700
EXCHANGE_WORD_OVERLAP = 80
EXCHANGE_ARTICLE_WORD_THRESHOLD = 900

ARTICLE_SUFFIX = r"(?:bis|ter|quater|quinquies|sexies|septies|octies|nouveau|\(\d+\))?"
EXCHANGE_ARTICLE_START_RE = re.compile(
    r"(?:^|\n)\s*"
    rf"(Article\s+premier|Article\s+\d+(?:\s*{ARTICLE_SUFFIX})?|Art\.?\s*\d+(?:\s*{ARTICLE_SUFFIX})?)"
    r"\s*(?:[\-–—:\.]|\s|$)",
    re.IGNORECASE,
)
EXCHANGE_STRUCTURE_RE = re.compile(
    r"(?:^|\n)\s*(TITRE|CHAPITRE|SECTION|Partie|LIVRE)\s+([^\n]{1,200})",
    re.IGNORECASE,
)
SOMMAIRE_RE = re.compile(
    r"(?:^|\n)\s*(?:SOMMAIRE|TABLE\s+DES\s+MATI[ÈE]RES)\b[\s\S]*?(?=\n\s*(?:TITRE|CHAPITRE|SECTION|Article|PARTIE|LIVRE)\s)",
    re.IGNORECASE,
)
BCT_HEADER_RE = re.compile(
    r"^\s*(?:Banque\s+Centrale\s+de\s+Tunisie|B\.?\s*C\.?\s*T\.?).*$",
    re.IGNORECASE | re.MULTILINE,
)
CIRCULAR_FILENAME_RE = re.compile(r"circulaire[_\- ]*(\d{4})[_\- ]*(\d+)", re.IGNORECASE)
DECRET_FILENAME_RE = re.compile(r"decret[_\- ]*(\d{2,4})[_\- ]*(\d+)", re.IGNORECASE)
DECRET_CONTENT_RE = re.compile(
    r"d[ée]cret\s+n[°o]?\s*(\d{2,4})\s*[-/]\s*(\d+)",
    re.IGNORECASE,
)
CIRCULAR_CONTENT_RE = re.compile(
    r"circulaire[^n°o]*n[°o]?\s*(\d{4})\s*[-/]\s*(\d+)",
    re.IGNORECASE,
)
CODE_TITLE_RE = re.compile(
    r"code\s+des\s+changes(?:\s+et\s+du\s+commerce\s+ext[ée]rieur)?",
    re.IGNORECASE,
)

_EXCHANGE_TAG_PATTERNS: List[Tuple[str, str]] = [
    (r"\bchange(s)?\b", "change"),
    (r"\bdevise(s)?\b", "devise"),
    (r"\br[ée]sident\b", "resident"),
    (r"\bnon[- ]r[ée]sident\b", "non_resident"),
    (r"\bbanque\b", "banque"),
    (r"\binterm[ée]diaire\s+agr[ée][ée]\b", "intermediaire_agree"),
    (r"\bBCT\b|\bbanque\s+centrale\b", "bct"),
    (r"\bpaiement\s+international\b|\bpaiements?\s+[àa]\s+l['’]etranger\b", "paiement_international"),
    (r"\binvestissement\s+[ée]tranger\b|\binvestissements?\s+[ée]trangers?\b", "investissement_etranger"),
    (r"\btransfert\b", "transfert"),
    (r"\bcompte\s+(?:en\s+)?devise(s)?\b", "compte_devises"),
    (r"\bcompte\s+convertible\b", "compte_convertible"),
    (r"\bcommerce\s+ext[ée]rieur\b", "commerce_exterieur"),
    (r"\bimportation\b|\bimport\b", "importation"),
    (r"\bexportation\b|\bexport\b", "exportation"),
    (r"\bexportateur\b|\bexportateurs\b", "exportateur"),
    (r"\brecettes?\s+d['']export\b|\bconservation\s+de\s+devises?\b", "conservation_devises"),
    (r"\ballocation\s+touristique\b|\btourisme\b", "allocation_touristique"),
    (r"\ballocation\s+professionnelle\b", "allocation_professionnelle"),
    (r"\b[ée]tudes?\s+[àa]\s+l['’]etranger\b", "etudes_etranger"),
    (r"\bfrais\s+m[ée]dicaux\b", "frais_medicaux"),
    (r"\bcession\s+(?:de\s+)?devise(s)?\b", "cession_devises"),
    (r"\bcr[ée]dit\s+documentaire\b", "credit_documentaire"),
    (r"\bdomiciliation\s+bancaire\b", "domiciliation_bancaire"),
    (r"\bgarantie\s+bancaire\b", "garantie_bancaire"),
    (r"\bop[ée]rations?\s+courantes\b", "operations_courantes"),
    (r"\bop[ée]rations?\s+financi[èe]res\b", "operations_financieres"),
    (r"\bcontr[ôo]le\s+des\s+changes\b", "controle_changes"),
    (r"\bautorisation\b|\bautoris[ée]\b", "autorisation"),
    (r"\bsanction(s)?\b|\bp[ée]nalit[ée](s)?\b|\brepression\b", "sanctions"),
    (r"\bd[ée]claration\b", "declaration"),
    (r"\br[èe]glement\b", "reglement"),
    (r"\bcession\b", "cession"),
    (r"\bobligation(s)?\b", "obligations"),
]

_EXCHANGE_KEYWORD_PATTERNS: List[Tuple[str, str]] = [
    (r"\btourisme\b|\ballocation\s+touristique\b", "tourisme"),
    (r"\ballocation\b", "allocation"),
    (r"\br[ée]sident\b|\bnon[- ]r[ée]sident\b", "resident"),
    (r"\bvoyage\b|\bd[ée]placement\b", "voyage"),
    (r"\bdevise(s)?\b", "devise"),
    (r"\bBCT\b|\bbanque\s+centrale\b", "BCT"),
    (r"\binterm[ée]diaire\s+agr[ée][ée]\b", "intermediaire_agree"),
    (r"\bimportation\b", "importation"),
    (r"\bexportation\b", "exportation"),
    (r"\btransfert\b", "transfert"),
    (r"\bcompte\s+convertible\b", "compte_convertible"),
    (r"\bcompte\s+(?:en\s+)?devise(s)?\b", "compte_devises"),
    (r"\bplafond\b|\blimite\b|\bseuil\b", "plafond"),
    (r"\bautorisation\b", "autorisation"),
    (r"\bsanction\b|\bp[ée]nalit[ée]\b|\bamende\b", "sanction"),
    (r"\bdocument(s)?\b|\bjustificatif(s)?\b|\bpi[èe]ce(s)?\b", "documents"),
    (r"\bproc[ée]dure\b", "procedure"),
    (r"\binvestissement\s+[ée]tranger\b", "investissement_etranger"),
    (r"\bcr[ée]dit\s+documentaire\b", "credit_documentaire"),
    (r"\bdomiciliation\b", "domiciliation"),
    (r"\b[ée]tudes?\s+[àa]\s+l['’]etranger\b", "etudes_etranger"),
    (r"\bfrais\s+m[ée]dicaux\b", "frais_medicaux"),
    (r"\bcession\b", "cession"),
    (r"\bchange\b|\bchanges\b", "change"),
    (r"\bcommerce\s+ext[ée]rieur\b", "commerce_exterieur"),
]

_KEYWORD_STOPWORDS = {
    "les", "des", "une", "un", "pour", "dans", "avec", "sur", "est", "sont", "qui", "que",
    "cette", "ces", "par", "aux", "son", "sa", "ses", "leur", "leurs", "dudit", "dite",
    "ladite", "present", "presente", "presente", "article", "articles", "code", "decret",
    "circulaire", "tunisie", "tunisien", "tunisienne", "peut", "doit", "etre", "avoir",
}


# -----------------------------------------------------------------------------
# Nettoyage et utilitaires texte
# -----------------------------------------------------------------------------
def clean_exchange_text(text: str) -> str:
    """Nettoyage spécifique droit des changes (sommaire, en-têtes BCT, etc.)."""
    cleaned = clean_text(text)
    cleaned = SOMMAIRE_RE.sub("\n", cleaned)
    cleaned = BCT_HEADER_RE.sub("", cleaned)
    cleaned = re.sub(r"^\s*\d+\s*$", "", cleaned, flags=re.MULTILINE)
    return cleaned.strip()


def count_words(text: str) -> int:
    return len((text or "").split())


def chunk_text_by_words(
    text: str,
    *,
    min_words: int = EXCHANGE_WORD_CHUNK_MIN,
    max_words: int = EXCHANGE_WORD_CHUNK_MAX,
    overlap_words: int = EXCHANGE_WORD_OVERLAP,
) -> List[str]:
    """Découpe intelligente par paragraphes/phrases (300-700 mots, overlap)."""
    text = (text or "").strip()
    if not text:
        return []
    if count_words(text) <= max_words:
        return [text]

    paragraphs = finance_split_into_paragraphs(text)
    chunks: List[str] = []
    current_words: List[str] = []

    def flush() -> None:
        nonlocal current_words
        if current_words:
            chunks.append(" ".join(current_words))
            current_words = []

    for paragraph in paragraphs:
        para_words = paragraph.split()
        if len(para_words) > max_words:
            flush()
            sentences = finance_split_into_sentences(paragraph)
            sent_buf: List[str] = []
            for sentence in sentences:
                sw = sentence.split()
                if len(sent_buf) + len(sw) > max_words and sent_buf:
                    chunks.append(" ".join(sent_buf))
                    overlap = sent_buf[-overlap_words:] if len(sent_buf) > overlap_words else sent_buf
                    sent_buf = overlap + sw
                else:
                    sent_buf.extend(sw)
            if sent_buf:
                chunks.append(" ".join(sent_buf))
            continue

        if current_words and (len(current_words) + len(para_words) > max_words) and len(current_words) >= min_words:
            flush()
            overlap = current_words[-overlap_words:] if len(current_words) > overlap_words else current_words
            current_words = overlap + para_words
        else:
            current_words.extend(para_words)

    flush()
    return chunks if chunks else [text]


def chunk_segment_body(body: str, document_type: str) -> List[str]:
    """Applique la stratégie de chunking selon le type de document."""
    body = (body or "").strip()
    if not body:
        return []

    words = count_words(body)
    if document_type == DOC_TYPE_CODE:
        if words <= EXCHANGE_ARTICLE_WORD_THRESHOLD:
            return [body]
        return chunk_text_by_words(body)

    if words <= EXCHANGE_WORD_CHUNK_MAX:
        return [body]
    return chunk_text_by_words(body)


# -----------------------------------------------------------------------------
# Découpage structurel
# -----------------------------------------------------------------------------
def exchange_split_into_articles(text: str) -> List[Dict[str, Any]]:
    """Découpage par article (Article N, Art. N, Article premier)."""
    annexe_match = ANNEXE_RE.search(text)
    main_text = text[: annexe_match.start()] if annexe_match else text

    headings = extract_headings(main_text)
    matches = list(EXCHANGE_ARTICLE_START_RE.finditer(main_text))
    articles: List[Dict[str, Any]] = []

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
            if level in ("LIVRE", "TITRE", "CHAPITRE"):
                current_chapter = f"{level} {label}".strip()
                current_section = None
            elif level == "SECTION":
                current_section = f"SECTION {label}".strip()
            heading_idx += 1

        preceding_start = matches[index - 1].end() if index > 0 else 0
        preceding_text = main_text[preceding_start:start]
        theme_lines: List[str] = []
        for line in preceding_text.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(r"^(Page \d+|N[°o]\s?\d+|Journal Officiel|T[ée]l[ée]charg[ée])", stripped):
                continue
            if HEADING_RE.match("\n" + stripped) or re.match(
                r"^(LIVRE|TITRE|CHAPITRE|SECTION)\b", stripped, re.IGNORECASE
            ):
                continue
            theme_lines.append(stripped)

        theme = " ".join(theme_lines[-3:]) if theme_lines else ""
        body = finance_strip_non_content_paragraphs(body)

        articles.append(
            {
                "article_label": normalize_article_label(article_label),
                "theme": theme[:300],
                "body": body,
                "chapter": current_chapter,
                "section": current_section,
            }
        )

    return articles


def exchange_split_by_structure(text: str) -> List[Dict[str, Any]]:
    """Découpage par chapitre / section / titre lorsqu'il n'y a pas d'articles."""
    matches = list(EXCHANGE_STRUCTURE_RE.finditer(text))
    if not matches:
        return []

    segments: List[Dict[str, Any]] = []
    current_chapter: Optional[str] = None
    current_section: Optional[str] = None

    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        level = match.group(1).upper()
        label = re.sub(r"\s+", " ", match.group(2)).strip()
        body = text[match.end():end].strip()

        if level in ("TITRE", "CHAPITRE", "LIVRE", "PARTIE"):
            current_chapter = f"{level} {label}"
            current_section = None
        elif level == "SECTION":
            current_section = f"SECTION {label}"

        body = finance_strip_non_content_paragraphs(body)
        if len(body) < 15:
            continue

        segments.append(
            {
                "article_label": None,
                "theme": label[:300],
                "body": body,
                "chapter": current_chapter,
                "section": current_section,
            }
        )

    return segments


def exchange_split_by_paragraphs(text: str) -> List[Dict[str, Any]]:
    """Dernier recours : paragraphes intelligents regroupés par taille."""
    chunks = chunk_text_by_words(text)
    return [
        {
            "article_label": None,
            "theme": "",
            "body": chunk,
            "chapter": None,
            "section": None,
        }
        for chunk in chunks
    ]


def extract_segments(text: str, document_type: str) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Extrait les segments selon la stratégie propre à chaque type de document."""
    stats = {"articles": 0, "sections": 0, "structure_blocks": 0}

    articles = exchange_split_into_articles(text)
    if articles:
        stats["articles"] = len(articles)
        return articles, stats

    if document_type in (DOC_TYPE_DECREE, DOC_TYPE_CIRCULAR):
        structural = exchange_split_by_structure(text)
        if structural:
            stats["structure_blocks"] = len(structural)
            stats["sections"] = sum(1 for seg in structural if seg.get("section"))
            return structural, stats

        paragraph_segments = exchange_split_by_paragraphs(text)
        stats["structure_blocks"] = len(paragraph_segments)
        return paragraph_segments, stats

    paragraph_segments = exchange_split_by_paragraphs(text)
    stats["structure_blocks"] = len(paragraph_segments)
    return paragraph_segments, stats


# -----------------------------------------------------------------------------
# Détection documents
# -----------------------------------------------------------------------------
def discover_exchange_pdfs(base_folder: Path) -> List[Path]:
    """Parcourt echange/ et echange/circulaire/ sans nom codé en dur."""
    pdfs: List[Path] = []
    if not base_folder.is_dir():
        return pdfs

    pdfs.extend(sorted(base_folder.glob("*.pdf")))
    circular_dir = base_folder / "circulaire"
    if circular_dir.is_dir():
        pdfs.extend(sorted(circular_dir.glob("*.pdf")))
    return pdfs


def detect_document_type(pdf_path: Path, base_folder: Path) -> str:
    """Déduit le type à partir du chemin et du nom de fichier."""
    try:
        rel_parent = pdf_path.relative_to(base_folder).parent.name.lower()
    except ValueError:
        rel_parent = ""

    name_lower = pdf_path.stem.lower()

    if rel_parent == "circulaire" or name_lower.startswith("circulaire"):
        return DOC_TYPE_CIRCULAR
    if "decret" in name_lower:
        return DOC_TYPE_DECREE
    if "code" in name_lower and ("change" in name_lower or "changes" in name_lower):
        return DOC_TYPE_CODE
    if CODE_TITLE_RE.search(name_lower.replace("_", " ")):
        return DOC_TYPE_CODE
    return DOC_TYPE_DECREE


def _format_number(year: str, serial: str) -> str:
    serial = serial.strip()
    if serial.isdigit() and len(serial) <= 2:
        serial = serial.zfill(2)
    return f"{year}-{serial}"


def extract_document_metadata(
    pdf_path: Path,
    document_type: str,
    text: str,
) -> Dict[str, Any]:
    """Extrait titre, année et numéro du document."""
    filename = pdf_path.name
    title = pdf_path.stem.replace("_", " ").strip()
    year: Optional[int] = None
    number = pdf_path.stem

    if document_type == DOC_TYPE_CIRCULAR:
        match = CIRCULAR_FILENAME_RE.search(filename) or CIRCULAR_CONTENT_RE.search(text[:4000])
        if match:
            year = int(match.group(1))
            number = _format_number(match.group(1), match.group(2))
            title = f"Circulaire BCT n° {number}"
        else:
            title = f"Circulaire BCT — {title}"

    elif document_type == DOC_TYPE_DECREE:
        match = DECRET_FILENAME_RE.search(filename) or DECRET_CONTENT_RE.search(text[:4000])
        if match:
            year_part = match.group(1)
            serial = match.group(2)
            if len(year_part) == 4:
                year = int(year_part)
                number = _format_number(year_part, serial)
            else:
                year = 1900 + int(year_part)
                number = f"{year_part}-{serial}"
            title = f"Décret n° {number} — application du Code des changes"
        else:
            header = re.search(r"DECRET[^\n]{5,200}", text[:2000], re.IGNORECASE)
            title = re.sub(r"\s+", " ", header.group(0)).strip() if header else title

    else:
        if CODE_TITLE_RE.search(text[:5000]):
            title = "Code des changes et du commerce extérieur"
        year_match = re.search(r"\bloi\s+n[°o]?\s*(\d{2})-(\d+)", text[:3000], re.IGNORECASE)
        if year_match:
            year = 1900 + int(year_match.group(1))
            number = f"{year_match.group(1)}-{year_match.group(2)}"
        else:
            number = "code-des-changes"

    if year is None:
        year_match = re.search(r"\b(19\d{2}|20\d{2})\b", text[:3000])
        if year_match:
            year = int(year_match.group(1))

    return {"title": title, "year": year, "number": number}


def resolve_collection_name(document_type: str, doc_meta: Dict[str, Any]) -> str:
    """Retourne le nom de collection Qdrant pour ce document."""
    if document_type == DOC_TYPE_CODE:
        return EXCHANGE_CODE_COLLECTION
    if document_type == DOC_TYPE_DECREE:
        return EXCHANGE_DECREE_COLLECTION
    return EXCHANGE_CIRCULAR_COLLECTION


def collection_is_indexed(client: QdrantClient, collection_name: str) -> bool:
    if not client.collection_exists(collection_name):
        return False
    return client.count(collection_name).count > 0


def source_file_is_indexed(
    client: QdrantClient,
    collection_name: str,
    source_file: str,
) -> bool:
    if not client.collection_exists(collection_name):
        return False
    result = client.count(
        collection_name,
        count_filter=qm.Filter(
            must=[
                qm.FieldCondition(
                    key="source_file",
                    match=qm.MatchValue(value=source_file),
                )
            ]
        ),
    )
    return result.count > 0


def delete_document_points(
    client: QdrantClient,
    collection_name: str,
    source_file: str,
) -> None:
    client.delete(
        collection_name=collection_name,
        points_selector=qm.FilterSelector(
            filter=qm.Filter(
                must=[
                    qm.FieldCondition(
                        key="source_file",
                        match=qm.MatchValue(value=source_file),
                    )
                ]
            )
        ),
    )


def document_is_indexed(
    client: QdrantClient,
    collection_name: str,
    source_file: str,
    document_type: str,
) -> bool:
    if document_type == DOC_TYPE_CIRCULAR:
        return source_file_is_indexed(client, collection_name, source_file)
    return collection_is_indexed(client, collection_name)


# -----------------------------------------------------------------------------
# Tags et mots-clés
# -----------------------------------------------------------------------------
def _strip_accents(text: str) -> str:
    return text.translate(
        str.maketrans("àâäéèêëîïôöùûüçÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ", "aaaeeeeiioouuucAAAEEEEIIOOUUUC")
    )


def extract_exchange_tags(theme: str, body: str) -> List[str]:
    """Tags article agrégés — conservés dans ``article_tags`` (Phase 1)."""
    return extract_article_tags(theme, body)


def extract_exchange_keywords(theme: str, body: str, tags: List[str]) -> List[str]:
    normalized = _strip_accents(f"{theme} {body}".lower())
    keywords: List[str] = []
    seen: Set[str] = set()

    for tag in tags:
        readable = tag.replace("_", " ")
        if readable not in seen:
            seen.add(readable)
            keywords.append(readable)

    for pattern, keyword in _EXCHANGE_KEYWORD_PATTERNS:
        if re.search(pattern, normalized, re.IGNORECASE) and keyword not in seen:
            seen.add(keyword)
            keywords.append(keyword)

    for token in re.findall(r"[a-zàâäéèêëîïôöùûüç]{4,}", body.lower()):
        plain = _strip_accents(token)
        if plain in _KEYWORD_STOPWORDS or plain in seen:
            continue
        if len(keywords) >= 15:
            break
        seen.add(plain)
        keywords.append(token)

    return keywords[:15]


# -----------------------------------------------------------------------------
# Payload Qdrant
# -----------------------------------------------------------------------------
def format_article_field(article_label: Optional[str]) -> Optional[str]:
    if not article_label:
        return None
    label = article_label.strip()
    if label.lower().startswith("art"):
        return label.replace("Art.", "Article").replace("Art ", "Article ")
    return label


def build_chunk_id(
    document_type: str,
    number: str,
    article_label: Optional[str],
    chunk_index: int,
) -> str:
    slug_source = f"{number}_{article_label or 'segment'}_{chunk_index}"
    slug = re.sub(r"[^a-zA-Z0-9\-_]+", "_", slug_source).strip("_").lower()
    digest = hashlib.md5(slug.encode("utf-8")).hexdigest()[:10]
    return f"{document_type}_{digest}"


def build_exchange_search_text(payload: Dict[str, Any]) -> str:
    """Rétrocompatibilité — format unifié Phase 5."""
    return build_search_text(payload)


def build_exchange_payloads_from_pdf(
    pdf_path: Path,
    base_folder: Path,
    collection_name: str,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Construit les payloads pour un PDF du dossier echange/."""
    source_file = pdf_path.name
    document_type = detect_document_type(pdf_path, base_folder)

    raw_text = extract_full_text(str(pdf_path))
    text = clean_exchange_text(raw_text)
    doc_meta = extract_document_metadata(pdf_path, document_type, text)

    segments, segment_stats = extract_segments(text, document_type)
    if document_type in (DOC_TYPE_CODE, DOC_TYPE_DECREE) and segment_stats["articles"]:
        check_article_sequence(segments, source_file)

    payloads: List[Dict[str, Any]] = []
    for segment in segments:
        body = segment.get("body") or ""
        if len(body) < 15:
            continue

        body_chunks = chunk_segment_body(body, document_type)
        article_label = segment.get("article_label")
        article_tags = extract_exchange_tags(segment.get("theme", ""), body)

        for chunk_index, chunk_text in enumerate(body_chunks):
            chunk_tags = extract_chunk_tags(chunk_text)
            keywords = extract_exchange_keywords(segment.get("theme", ""), chunk_text, chunk_tags)
            chunk_id = build_chunk_id(document_type, doc_meta["number"], article_label, chunk_index)
            point_key = make_point_key(
                document_type.upper(),
                article_label or "SEG",
                chunk_index + 1,
                document_number=doc_meta["number"],
            )

            # Raw facts only — article type / tags / text / search_text owned by finalize.
            raw: Dict[str, Any] = {
                "document_type": document_type,
                "title": doc_meta["title"],
                "year": doc_meta["year"],
                "number": doc_meta["number"],
                "section": segment.get("section"),
                "chapter": segment.get("chapter"),
                "chunk_id": chunk_id,
                "keywords": keywords,
                "domain": EXCHANGE_DOMAIN,
                "category": EXCHANGE_CATEGORY,
                "source_file": source_file,
                "theme": segment.get("theme", ""),
                "summary": generate_summary(chunk_text),
                "references": extract_references(chunk_text),
                "article_label": article_label,
                "chunk_index": chunk_index,
                "chunk_total": len(body_chunks),
                "word_count": count_words(chunk_text),
                "chunk_length": len(chunk_text),
                "topic": detect_chunk_topic(
                    title=doc_meta["title"],
                    theme=segment.get("theme", ""),
                    body=chunk_text,
                    article_label=article_label or "",
                ),
            }
            payloads.append(
                finalize_chunk_payload(
                    raw,
                    chunk_text=chunk_text,
                    article_tags=article_tags,
                    legal_domain="exchange",
                    point_key=point_key,
                    title=doc_meta["title"],
                    collection=collection_name,
                    apply_geography=False,
                )
            )

    log_info = {
        **doc_meta,
        "document_type": document_type,
        "collection": collection_name,
        "source_file": source_file,
        **segment_stats,
        "chunks": len(payloads),
        "tokens_estimate": sum(p["word_count"] for p in payloads),
    }
    return payloads, log_info


_EXCHANGE_PAYLOAD_INDEXES = [
    ("document_type", qm.PayloadSchemaType.KEYWORD),
    ("domain", qm.PayloadSchemaType.KEYWORD),
    ("category", qm.PayloadSchemaType.KEYWORD),
    ("year", qm.PayloadSchemaType.INTEGER),
    ("number", qm.PayloadSchemaType.KEYWORD),
    ("source_file", qm.PayloadSchemaType.KEYWORD),
    ("chunk_id", qm.PayloadSchemaType.KEYWORD),
    ("tags", qm.PayloadSchemaType.KEYWORD),
    ("keywords", qm.PayloadSchemaType.KEYWORD),
    ("topic", qm.PayloadSchemaType.KEYWORD),
    *_LEGAL_METADATA_INDEXES,
]


def ensure_exchange_collection(
    client: QdrantClient,
    collection_name: str,
    recreate: bool = False,
) -> None:
    ensure_collection(
        client,
        collection_name,
        recreate,
        payload_indexes=_EXCHANGE_PAYLOAD_INDEXES,
        created_message="Collection '{collection}' créée (dense + bm25, distance Cosine).",
        existing_message="Collection '{collection}' déjà existante.",
    )
    ensure_payload_indexes(client, collection_name, _LEGAL_METADATA_INDEXES)


# -----------------------------------------------------------------------------
# Qdrant
# -----------------------------------------------------------------------------


def estimate_tokens(payloads: List[Dict[str, Any]]) -> int:
    return sum(int(p.get("word_count", 0)) for p in payloads)


def index_exchange(
    folder: str = EXCHANGE_DEFAULT_FOLDER,
    pdf: Optional[str] = None,
    recreate: bool = False,
    force: bool = False,
) -> None:
    base_folder = Path(folder)
    if pdf:
        pdf_paths = [Path(pdf)]
    else:
        pdf_paths = discover_exchange_pdfs(base_folder)

    if not pdf_paths:
        print(f"Aucun PDF trouvé dans {base_folder.resolve()}", file=sys.stderr)
        return

    client = get_qdrant_client()
    total_docs = len(pdf_paths)
    total_chunks_indexed = 0
    collections_touched: Dict[str, int] = {}
    circular_collection_recreated = False
    global_start = time.perf_counter()

    print(f"Dossier : {base_folder.resolve()}")
    print(f"Modèle : {EMBEDDING_MODEL_NAME}")
    print("Collections : exchange_code | exchange_decree | exchange_circular")
    print(f"Documents détectés : {total_docs}\n")

    for doc_index, pdf_path in enumerate(pdf_paths, start=1):
        if not pdf_path.is_file():
            print(f"[{doc_index}/{total_docs}] Fichier introuvable : {pdf_path}", file=sys.stderr)
            continue

        source_file = pdf_path.name
        document_type = detect_document_type(pdf_path, base_folder)

        extract_start = time.perf_counter()
        try:
            raw_text = extract_full_text(str(pdf_path))
            text = clean_exchange_text(raw_text)
            doc_meta = extract_document_metadata(pdf_path, document_type, text)
            collection_name = resolve_collection_name(document_type, doc_meta)
        except Exception as exc:
            print(f"[{doc_index}/{total_docs}] {source_file} — erreur métadonnées : {exc}", file=sys.stderr)
            continue

        print(f"[{doc_index}/{total_docs}] Document : {source_file}")
        print(f"  Collection cible : {collection_name}")

        already_indexed = document_is_indexed(
            client, collection_name, source_file, document_type
        )
        if already_indexed and not force and not recreate:
            if document_type == DOC_TYPE_CIRCULAR:
                print(f"  -> Déjà indexé dans {collection_name}, ignoré (utilisez --force).\n")
            else:
                count = client.count(collection_name).count
                print(f"  -> Déjà indexé ({count} points), ignoré (utilisez --force).\n")
            continue

        try:
            payloads, log_info = build_exchange_payloads_from_pdf(
                pdf_path, base_folder, collection_name
            )
        except Exception as exc:
            print(f"  Erreur extraction : {exc}", file=sys.stderr)
            continue
        extract_time = time.perf_counter() - extract_start

        if not payloads:
            print("  Aucun chunk extrait.\n")
            continue

        if document_type == DOC_TYPE_CIRCULAR:
            doc_recreate = recreate and not circular_collection_recreated
            if doc_recreate:
                circular_collection_recreated = True
            elif force and already_indexed:
                delete_document_points(client, collection_name, source_file)
            ensure_exchange_collection(client, collection_name, recreate=doc_recreate)
        else:
            doc_recreate = recreate or (force and already_indexed)
            ensure_exchange_collection(client, collection_name, recreate=doc_recreate)

        print(f"  Type           : {log_info['document_type']}")
        print(f"  Titre          : {log_info['title']}")
        print(f"  Articles       : {log_info.get('articles', 0)}")
        print(f"  Sections       : {log_info.get('sections', 0)}")
        print(f"  Blocs structure: {log_info.get('structure_blocks', 0)}")
        print(f"  Chunks         : {log_info['chunks']}")
        print(f"  Tokens (est.)  : {estimate_tokens(payloads)}")
        print(f"  Extraction     : {extract_time:.1f}s")

        embed_start = time.perf_counter()
        indexed = index_payloads(client, payloads, collection_name, batch_size=UPSERT_BATCH_SIZE)
        index_time = time.perf_counter() - embed_start

        total_chunks_indexed += indexed
        collections_touched[collection_name] = client.count(collection_name).count

        print(f"  Embedding+index: {index_time:.1f}s")
        print(f"  Progression    : {doc_index}/{total_docs} documents | {total_chunks_indexed} chunks indexés\n")

    total_time = time.perf_counter() - global_start
    print(f"Terminé en {total_time:.1f}s. {total_chunks_indexed} chunk(s) indexé(s) cette session.")
    if collections_touched:
        print("Collections mises à jour :")
        for name, count in sorted(collections_touched.items()):
            print(f"  - {name} : {count} point(s)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexe la base juridique droit des changes (echange/) dans Qdrant.",
    )
    parser.add_argument(
        "--folder",
        default=EXCHANGE_DEFAULT_FOLDER,
        help=f"Dossier racine contenant les PDF (défaut : {EXCHANGE_DEFAULT_FOLDER})",
    )
    parser.add_argument("--pdf", default=None, help="Indexer un seul PDF")
    parser.add_argument("--recreate", action="store_true", help="Recréer chaque collection avant indexation")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Réindexer même si la collection cible existe déjà",
    )
    args = parser.parse_args()

    index_exchange(
        folder=args.folder,
        pdf=args.pdf,
        recreate=args.recreate,
        force=args.force,
    )


if __name__ == "__main__":
    main()