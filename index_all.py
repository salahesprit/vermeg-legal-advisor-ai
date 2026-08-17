#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unified Qdrant indexer.

This file merges the previous indexing scripts into one entry point:
- finance laws
- investment law
- investment decrets

The shared text-processing and Qdrant helpers are defined once and reused
by the three indexation pipelines.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import sys
import uuid
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

from torch_device import device_summary, resolve_torch_device
from indexing.payload_builder import (
    build_article_tags,
    build_search_text,
    finalize_chunk_payload,
    make_point_key,
    make_stable_point_id,
)

try:
    from fastembed import SparseTextEmbedding
except ImportError:  # pragma: no cover - optional at import time
    SparseTextEmbedding = None


# -----------------------------------------------------------------------------
# Global configuration
# -----------------------------------------------------------------------------
QDRANT_HOST = os.environ.get("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.environ.get("QDRANT_PORT", 6333))

EMBEDDING_MODEL_NAME = "BAAI/bge-m3"
EMBEDDING_DIM = 1024
SPARSE_MODEL_NAME = "Qdrant/bm25"
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "bm25"

QDRANT_TIMEOUT = 120
UPSERT_BATCH_SIZE = 24
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 5

MAX_CHUNK_CHARS = 1800
CHUNK_OVERLAP = 200
ARTICLE_CHUNK_THRESHOLD = 900
MAX_STORED_ARTICLE_CHARS = 4000
SUMMARY_MAX_WORDS = 40

COLLECTION_PREFIX = "lois_finances_tn"
UNKNOWN_YEAR_SUFFIX = "annee_inconnue"

FINANCE_YEARS = (2024, 2025, 2026)
ALWAYS_QUERY_COLLECTIONS = (
    "investment_law",
    "investment_decrets",
    "company_code",
)

COMPANY_CODE_COLLECTION = "company_code"
COMPANY_CODE_DEFAULT_PDF = "tn042fr.pdf"

INVESTMENT_LAW_COLLECTION = "investment_law"
INVESTMENT_LAW_DOCUMENT_TYPE = "law"
INVESTMENT_LAW_FAMILY = "investment"
INVESTMENT_LAW_NUMBER = "2016-71"
INVESTMENT_LAW_DATE = "30 septembre 2016"
INVESTMENT_LAW_TITLE = "Loi de l'investissement"
INVESTMENT_LAW_YEAR = 2016
INVESTMENT_LAW_DEFAULT_PDF = "tn080fr.pdf"

INVESTMENT_DECRETS_COLLECTION = "investment_decrets"
INVESTMENT_DECRETS_DOCUMENT_TYPE = "decret"
INVESTMENT_DECRETS_FAMILY = "investment"
INVESTMENT_DECRETS_DEFAULT_FOLDER = "decret_applicatif"
INVESTMENT_DECRETS_DEFAULT_FOLDERS = [
    INVESTMENT_DECRETS_DEFAULT_FOLDER,
    "laws/decrets_applicatifs",
    "decrets_applicatifs",
]

# Index payload communs (Phase 2 — métadonnées juridiques structurées).
_LEGAL_METADATA_INDEXES: List[Tuple[str, qm.PayloadSchemaType]] = [
    ("article_tags", qm.PayloadSchemaType.KEYWORD),
    ("point_key", qm.PayloadSchemaType.KEYWORD),
    ("legal_domain", qm.PayloadSchemaType.KEYWORD),
    ("legal_topic", qm.PayloadSchemaType.KEYWORD),
    ("beneficiary_type", qm.PayloadSchemaType.KEYWORD),
    ("employment_status", qm.PayloadSchemaType.KEYWORD),
    ("entity_type", qm.PayloadSchemaType.KEYWORD),
    ("sector", qm.PayloadSchemaType.KEYWORD),
    ("advantage_type", qm.PayloadSchemaType.KEYWORD),
]


# -----------------------------------------------------------------------------
# Common text helpers
# -----------------------------------------------------------------------------
ARTICLE_SUFFIX = r"(?:bis|ter|quater|quinquies|sexies|septies|octies|nouveau)"
ARTICLE_START_RE = re.compile(
    r"(?:^|\n)\s*"
    r"(Article\s+premier"
    r"|Art\.?\s*\d+"
    r"(?:\s*" + ARTICLE_SUFFIX + r"|\s*\(" + ARTICLE_SUFFIX + r"\))?"
    r")\s*(?:[\-–—:\.]\s*|(?=[A-ZÀ-Ý]))",
    re.IGNORECASE,
)
ARTICLE_SUFFIX_RE = re.compile(r"\b" + ARTICLE_SUFFIX + r"\b|\(" + ARTICLE_SUFFIX + r"\)", re.IGNORECASE)
ANNEXE_RE = re.compile(r"(?:^|\n)\s*ANNEXE(?:S)?\b", re.IGNORECASE)
HEADING_RE = re.compile(r"(?:^|\n)\s*(LIVRE|TITRE|CHAPITRE|SECTION)\s+([^\n]{1,150})", re.IGNORECASE)
LAW_HEADER_RE = re.compile(
    r"Loi n[°o]\s*([\d\-]+)\s+du\s+([^,]+),\s*portant\s+loi\s+de\s+finances\s+pour\s+l['’]ann[ée]e\s+(\d{4})",
    re.IGNORECASE,
)
FILENAME_RE = re.compile(r"L(\d{4})_0*(\d+)-F(\d{4})_(\d+)")
ARTICLE_REF_RE = re.compile(
    r"l['’]article\s+(\d+)(?:\s*\([^)]*\))?\s+du\s+code|"
    r"l['’]article\s+(\d+)\s+de\s+la\s+loi\s+n[°o]\s*([\d\-]+)",
    re.IGNORECASE,
)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_PAGE_NUMBER_LINE_RE = re.compile(r"^\s*(?:page\s*\d+(?:\s*/\s*\d+)?|\d+\s*/\s*\d+|-\s*\d+\s*-)\s*$", re.IGNORECASE | re.MULTILINE)
_HEADER_FOOTER_LINE_RE = re.compile(
    r"^\s*(?:Journal Officiel(?:\s+de\s+la\s+R[ée]publique\s+Tunisienne)?.*"
    r"|J\.?\s*O\.?\s*R\.?\s*T\.?.*"
    r"|T[ée]l[ée]charg[ée]\s+.*)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_DECORATIVE_LINE_RE = re.compile(r"^\s*[-_=]{3,}\s*$", re.MULTILINE)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[\.;:!?])\s+(?=[A-ZÀ-Ý0-9«\"'(])")
_LIST_MARKER_RE = re.compile(r"^([-•*]|\d+[\.\)]|\(?[a-zA-Z]\)|\(?[ivxlcdmIVXLCDM]+\))\s")
_TABULAR_LINE_RE = re.compile(r"\s{3,}|\t")


def clean_text(text: str) -> str:
    cleaned = _CONTROL_CHARS_RE.sub("", text)
    cleaned = _HEADER_FOOTER_LINE_RE.sub("", cleaned)
    cleaned = _DECORATIVE_LINE_RE.sub("", cleaned)
    cleaned = _PAGE_NUMBER_LINE_RE.sub("", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    cleaned = "\n".join(line.rstrip() for line in cleaned.split("\n"))
    cleaned = _MULTI_BLANK_LINES_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def extract_full_text(pdf_path: str) -> str:
    doc = fitz.open(pdf_path)
    pages = [page.get_text("text") for page in doc]
    doc.close()
    return "\n".join(pages)


def detect_law_metadata(text: str, filename: str) -> Dict[str, Any]:
    meta = {"source_file": filename, "law_number": None, "law_date": None, "fiscal_year": None, "title": None}
    match = LAW_HEADER_RE.search(text)
    if match:
        meta["law_number"] = match.group(1).strip()
        meta["law_date"] = match.group(2).strip()
        meta["fiscal_year"] = int(match.group(3))
        meta["title"] = re.sub(r"\s+", " ", match.group(0)).strip()

    filename_match = FILENAME_RE.search(filename)
    if filename_match:
        law_year, law_num = filename_match.group(1), filename_match.group(2)
        if not meta["law_number"]:
            meta["law_number"] = f"{law_year}-{law_num}"
        if not meta["fiscal_year"]:
            meta["fiscal_year"] = int(law_year) + 1

    if not meta["title"]:
        if meta["law_number"] and meta["fiscal_year"]:
            meta["title"] = f"Loi n {meta['law_number']} portant loi de finances pour l'annee {meta['fiscal_year']}"
        elif meta["fiscal_year"]:
            meta["title"] = f"Loi de finances {meta['fiscal_year']}"

    return meta


def extract_headings(text: str) -> List[Tuple[int, str, str]]:
    headings: List[Tuple[int, str, str]] = []
    for match in HEADING_RE.finditer(text):
        level = match.group(1).upper()
        label = re.sub(r"\s+", " ", match.group(2)).strip()
        headings.append((match.start(), level, label))
    return headings


def finance_looks_like_section_title(paragraph: str, next_paragraph: Optional[str] = None) -> bool:
    text = re.sub(r"\s+", " ", (paragraph or "")).strip()
    if not text:
        return False
    if HEADING_RE.match("\n" + text) or re.match(r"^(LIVRE|TITRE|CHAPITRE|SECTION)\b", text, re.IGNORECASE):
        return True
    if re.match(r"^(Article\s+premier|Art\.?\s*\d+)", text, re.IGNORECASE):
        return False
    if text.endswith((".", ":", ";", "!", "?")):
        return False
    words = text.split()
    if len(words) > 12 or len(text) > 120:
        return False
    if re.search(r"\d|%|n[°o]\s*\d|\barticle\b", text, re.IGNORECASE):
        return False
    if next_paragraph:
        next_text = next_paragraph.strip()
        if re.match(r"^(Article\s+premier|Art\.?\s*\d+)", next_text, re.IGNORECASE):
            return True
    title_case_like = sum(1 for word in words if word[:1].isupper()) >= max(1, len(words) // 2)
    return title_case_like or len(words) <= 6


def finance_split_into_paragraphs(text: str) -> List[str]:
    raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(raw_paragraphs) > 1:
        return raw_paragraphs

    lines = text.split("\n")
    paragraphs: List[str] = []
    current: List[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            if current:
                paragraphs.append(" ".join(current).strip())
                current = []
            continue
        if current and _LIST_MARKER_RE.match(stripped):
            paragraphs.append(" ".join(current).strip())
            current = [stripped]
        else:
            current.append(stripped)
    if current:
        paragraphs.append(" ".join(current).strip())
    return [p for p in paragraphs if p]


def finance_strip_non_content_paragraphs(text: str) -> str:
    paragraphs = finance_split_into_paragraphs(text)
    if not paragraphs:
        return text.strip()

    cleaned: List[str] = []
    for idx, paragraph in enumerate(paragraphs):
        next_paragraph = paragraphs[idx + 1] if idx + 1 < len(paragraphs) else None
        if finance_looks_like_section_title(paragraph, next_paragraph):
            continue
        cleaned.append(paragraph)

    return "\n\n".join(cleaned).strip()


def split_into_articles(text: str) -> List[Dict[str, Any]]:
    annexe_match = ANNEXE_RE.search(text)
    main_text = text[: annexe_match.start()] if annexe_match else text

    headings = extract_headings(main_text)
    matches = list(ARTICLE_START_RE.finditer(main_text))
    articles = []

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

        theme_lines = []
        for line in preceding_text.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(r"^(Page \d+|N[°o]\s?\d+|Journal Officiel|T[ée]l[ée]charg[ée])", stripped):
                continue
            if HEADING_RE.match("\n" + stripped) or re.match(r"^(LIVRE|TITRE|CHAPITRE|SECTION)\b", stripped, re.IGNORECASE):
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


def extract_article_number(label: str) -> Optional[int]:
    match = re.search(r"(\d+)", label)
    return int(match.group(1)) if match else None


def extract_article_suffix(label: str) -> Optional[str]:
    match = ARTICLE_SUFFIX_RE.search(label)
    if not match:
        return None
    return match.group(0).strip("()").lower()


def normalize_article_label(label: str) -> str:
    label = label.strip()
    if label.lower().startswith("article premier"):
        return "Art. 1"
    return re.sub(r"\s+", " ", label)


def extract_references(text: str) -> List[str]:
    refs = set()
    for match in re.finditer(r"loi\s+n[°o]\s?[\d\-]+", text, re.IGNORECASE):
        refs.add(re.sub(r"\s+", " ", match.group(0)))
    for match in re.finditer(r"d[ée]cret-loi\s+n[°o]\s?[\d\-]+", text, re.IGNORECASE):
        refs.add(re.sub(r"\s+", " ", match.group(0)))
    return sorted(refs)


def detect_status(text: str) -> str:
    low = text.lower()
    if "sont abrog" in low or "est abrog" in low:
        return "abroge_ou_remplace"
    if "nouveau" in low[:120] or re.search(r"\(nouveau\)", text[:120], re.IGNORECASE):
        return "disposition_nouvelle"
    if "est modifi" in low or "sont modifi" in low or "est ajout" in low or "sont ajout" in low:
        return "modification"
    return "standard"


def extract_article_links(text: str) -> List[Dict[str, Optional[str]]]:
    links = []
    for match in ARTICLE_REF_RE.finditer(text):
        if match.group(1):
            links.append({"article": match.group(1), "loi": None})
        elif match.group(2):
            links.append({"article": match.group(2), "loi": match.group(3)})

    seen = set()
    unique: List[Dict[str, Optional[str]]] = []
    for link in links:
        key = (link["article"], link["loi"])
        if key not in seen:
            seen.add(key)
            unique.append(link)
    return unique


def check_article_sequence(articles: List[Dict[str, Any]], source_file: str) -> None:
    numbers = []
    for article in articles:
        number = extract_article_number(article["article_label"])
        suffix = extract_article_suffix(article["article_label"])
        if number is not None and suffix is None:
            numbers.append(number)

    gaps = []
    for previous, current in zip(numbers, numbers[1:]):
        if current - previous > 1:
            gaps.append((previous, current))

    if gaps:
        print(
            f"  [!] {source_file} : {len(gaps)} rupture(s) de numerotation d'articles detectee(s) (ex: {gaps[:5]}).",
            file=sys.stderr,
        )


def finance_split_into_sentences(text: str) -> List[str]:
    sentences = _SENTENCE_BOUNDARY_RE.split(text.strip())
    return [sentence.strip() for sentence in sentences if sentence.strip()]


def finance_is_table_like(paragraph: str) -> bool:
    lines = [line for line in paragraph.split("\n") if line.strip()]
    if len(lines) < 2:
        return False
    tabular_lines = sum(1 for line in lines if _TABULAR_LINE_RE.search(line))
    return (tabular_lines / len(lines)) >= 0.5


def finance_chunk_article_text(text: str, threshold: int = ARTICLE_CHUNK_THRESHOLD) -> List[str]:
    text = text.strip()
    if len(text) <= threshold:
        return [text]

    paragraphs = finance_split_into_paragraphs(text)
    expanded_paragraphs: List[str] = []

    for paragraph in paragraphs:
        if len(paragraph) <= threshold or finance_is_table_like(paragraph):
            expanded_paragraphs.append(paragraph)
            continue

        sentences = finance_split_into_sentences(paragraph)
        current_group = ""
        for sentence in sentences:
            candidate = f"{current_group} {sentence}".strip() if current_group else sentence
            if len(candidate) <= threshold:
                current_group = candidate
            else:
                if current_group:
                    expanded_paragraphs.append(current_group)
                current_group = sentence
        if current_group:
            expanded_paragraphs.append(current_group)

    chunks: List[str] = []
    current_chunk: List[str] = []
    current_len = 0

    for paragraph in expanded_paragraphs:
        paragraph_len = len(paragraph) + 2
        if current_chunk and (current_len + paragraph_len) > threshold:
            chunks.append("\n\n".join(current_chunk))
            overlap_paragraph = current_chunk[-1]
            overlap_len = len(overlap_paragraph) + 2
            if overlap_len + paragraph_len <= threshold * 1.2:
                current_chunk = [overlap_paragraph, paragraph]
                current_len = overlap_len + paragraph_len
            else:
                current_chunk = [paragraph]
                current_len = paragraph_len
        else:
            current_chunk.append(paragraph)
            current_len += paragraph_len

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    return chunks if chunks else [text]


def finance_chunk_long_text(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> List[str]:
    if len(text) <= max_chars:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def generate_summary(text: str, max_words: int = SUMMARY_MAX_WORDS) -> str:
    text = text.strip()
    if not text:
        return ""
    paragraphs = finance_split_into_paragraphs(text)
    first_paragraph = paragraphs[0] if paragraphs else text
    sentences = finance_split_into_sentences(first_paragraph)
    summary_source = sentences[0] if sentences else first_paragraph
    words = summary_source.split()
    if len(words) > max_words:
        summary_source = " ".join(words[:max_words]) + "..."
    return summary_source.strip()


def finance_build_search_text(payload: Dict[str, Any]) -> str:
    """Rétrocompatibilité — délègue au format unifié Phase 5."""
    return build_search_text(payload)


def get_dense_embedding_text(payload: Dict[str, Any]) -> str:
    return f"passage: {payload['search_text']}"


@lru_cache(maxsize=1)
def get_dense_model() -> SentenceTransformer:
    device = resolve_torch_device()
    print(f"[device] Indexation embeddings : {device_summary()}")
    return SentenceTransformer(EMBEDDING_MODEL_NAME, device=device)


@lru_cache(maxsize=1)
def get_sparse_model() -> SparseTextEmbedding:
    if SparseTextEmbedding is None:
        raise ImportError("fastembed is required to index documents. Install it with: pip install fastembed")
    return SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)


def get_qdrant_client() -> QdrantClient:
    try:
        client = QdrantClient(
            host=QDRANT_HOST,
            port=QDRANT_PORT,
            grpc_port=6334,
            prefer_grpc=True,
            timeout=QDRANT_TIMEOUT,
        )
        client.get_collections()
        return client
    except Exception:
        print("Avertissement: port gRPC (6334) injoignable, repli sur REST (plus lent).")
        return QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, timeout=QDRANT_TIMEOUT, check_compatibility=False)


def upsert_with_retry(
    client: QdrantClient,
    collection_name: str,
    points: List[qm.PointStruct],
    max_retries: int = MAX_RETRIES,
) -> None:
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            client.upsert(collection_name=collection_name, points=points)
            return
        except Exception as error:
            last_error = error
            wait = RETRY_BACKOFF_SECONDS * attempt
            print(
                f"  [!] Echec batch (tentative {attempt}/{max_retries}) : {error!r} -> nouvelle tentative dans {wait}s"
            )
            import time as _time

            _time.sleep(wait)
    raise RuntimeError(f"Echec definitif de l'upsert apres {max_retries} tentatives") from last_error


def ensure_collection(
    client: QdrantClient,
    collection_name: str,
    recreate: bool,
    payload_indexes: List[Tuple[str, qm.PayloadSchemaType]],
    created_message: str,
    existing_message: str,
) -> None:
    exists = client.collection_exists(collection_name)
    if exists and recreate:
        client.delete_collection(collection_name)
        exists = False

    if not exists:
        client.create_collection(
            collection_name=collection_name,
            vectors_config={
                DENSE_VECTOR_NAME: qm.VectorParams(size=EMBEDDING_DIM, distance=qm.Distance.COSINE),
            },
            sparse_vectors_config={
                SPARSE_VECTOR_NAME: qm.SparseVectorParams(modifier=qm.Modifier.IDF),
            },
        )
        for field, schema in payload_indexes:
            client.create_payload_index(collection_name, field_name=field, field_schema=schema)
        print(created_message.format(collection=collection_name))
    else:
        print(existing_message.format(collection=collection_name))


def ensure_payload_indexes(
    client: QdrantClient,
    collection_name: str,
    payload_indexes: List[Tuple[str, qm.PayloadSchemaType]],
) -> None:
    """Crée les index payload manquants sur une collection existante (idempotent)."""
    if not client.collection_exists(collection_name):
        return
    for field, schema in payload_indexes:
        try:
            client.create_payload_index(collection_name, field_name=field, field_schema=schema)
        except Exception:
            pass


def _resolve_point_id(payload: Dict[str, Any]) -> str:
    """ID Qdrant stable (Phase 6) ou UUID aléatoire en repli."""
    if payload.get("point_id"):
        return str(payload["point_id"])
    if payload.get("point_key"):
        return make_stable_point_id(str(payload["point_key"]))
    return str(uuid.uuid4())


def index_payloads(
    client: QdrantClient,
    payloads: List[Dict[str, Any]],
    collection_name: str,
    batch_size: int = UPSERT_BATCH_SIZE,
) -> int:
    dense_model = get_dense_model()
    sparse_model = get_sparse_model()

    texts_dense = [get_dense_embedding_text(payload) for payload in payloads]
    texts_sparse = [payload["search_text"] for payload in payloads]

    print(f"Calcul des embeddings denses ({EMBEDDING_MODEL_NAME})...")
    dense_vectors = dense_model.encode(texts_dense, show_progress_bar=True, normalize_embeddings=True)

    print(f"Calcul des embeddings sparses ({SPARSE_MODEL_NAME})...")
    sparse_vectors = list(sparse_model.embed(texts_sparse))

    print(f"Indexation dans '{collection_name}' ({len(payloads)} articles)...")
    indexed = 0
    for start in tqdm(range(0, len(payloads), batch_size), desc="Upsert Qdrant"):
        batch_payloads = payloads[start:start + batch_size]
        batch_dense = dense_vectors[start:start + batch_size]
        batch_sparse = sparse_vectors[start:start + batch_size]

        points = [
            qm.PointStruct(
                id=_resolve_point_id(payload),
                vector={
                    DENSE_VECTOR_NAME: dense_vec.tolist(),
                    SPARSE_VECTOR_NAME: qm.SparseVector(indices=sparse_vec.indices.tolist(), values=sparse_vec.values.tolist()),
                },
                payload=payload,
            )
            for payload, dense_vec, sparse_vec in zip(batch_payloads, batch_dense, batch_sparse)
        ]
        upsert_with_retry(client, collection_name, points)
        indexed += len(points)

    return indexed


# -----------------------------------------------------------------------------
# Finance pipeline
# -----------------------------------------------------------------------------
def get_collection_name(fiscal_year: Optional[int]) -> str:
    suffix = str(fiscal_year) if fiscal_year else UNKNOWN_YEAR_SUFFIX
    return f"{COLLECTION_PREFIX}_{suffix}"


def build_finance_point_payload(
    article: Dict[str, Any],
    law_meta: Dict[str, Any],
    *,
    chunk_text: str,
    chunk_index: int,
    chunk_total: int,
    full_article_text: str,
    truncated: bool,
) -> Dict[str, Any]:
    article_tags = build_article_tags(article.get("theme", ""), article["body"])
    article_label = normalize_article_label(article["article_label"])
    article_number = extract_article_number(article_label)
    article_suffix = extract_article_suffix(article_label)
    article_key = f"{law_meta['fiscal_year']}_{law_meta['law_number']}_{article_label}"
    point_key = make_point_key(
        f"LF{law_meta['fiscal_year']}",
        article_label,
        chunk_index + 1,
        year=law_meta["fiscal_year"],
    )

    # Raw facts only — types / tags / search_text / legal metadata owned by finalize.
    raw: Dict[str, Any] = {
        "source_file": law_meta["source_file"],
        "document_type": "finance_law",
        "title": law_meta["title"],
        "law_number": law_meta["law_number"],
        "law_date": law_meta["law_date"],
        "fiscal_year": law_meta["fiscal_year"],
        "year": law_meta["fiscal_year"],
        "article_label": article_label,
        "article_number": article_number,
        "article_suffix": article_suffix,
        "article_key": article_key,
        "chapter": article.get("chapter"),
        "section": article.get("section"),
        "theme": article.get("theme"),
        "summary": generate_summary(article["body"]),
        "status": detect_status(article["body"]),
        "references": extract_references(article["body"]),
        "links_to_articles": extract_article_links(article["body"]),
        "chunk_index": chunk_index,
        "chunk_total": chunk_total,
        "truncated": truncated,
        "word_count": len(chunk_text.split()),
        "chunk_length": len(chunk_text),
        "full_article_text": full_article_text,
    }
    return finalize_chunk_payload(
        raw,
        chunk_text=chunk_text,
        article_tags=article_tags,
        legal_domain="finance",
        point_key=point_key,
        title=law_meta["title"],
        collection=get_collection_name(law_meta.get("fiscal_year")),
    )


def build_finance_payloads_from_pdf(pdf_path: Path) -> List[Dict[str, Any]]:
    source_file = pdf_path.name
    raw_text = extract_full_text(str(pdf_path))
    text = clean_text(raw_text)
    law_meta = detect_law_metadata(text, source_file)

    articles = split_into_articles(text)
    check_article_sequence(articles, source_file)

    payloads: List[Dict[str, Any]] = []
    for article in articles:
        if len(article["body"]) < 15:
            continue
        article_chunks = finance_chunk_article_text(article["body"])
        full_text_for_payload = article["body"]
        truncated = False
        if len(full_text_for_payload) > MAX_STORED_ARTICLE_CHARS:
            full_text_for_payload = (
                full_text_for_payload[:MAX_STORED_ARTICLE_CHARS]
                + "\n[...texte tronque, voir le JORT pour le detail complet...]"
            )
            truncated = True

        for chunk_index, chunk_text in enumerate(article_chunks):
            payloads.append(
                build_finance_point_payload(
                    article,
                    law_meta,
                    chunk_text=chunk_text,
                    chunk_index=chunk_index,
                    chunk_total=len(article_chunks),
                    full_article_text=full_text_for_payload,
                    truncated=truncated,
                )
            )
    return payloads


def ensure_finance_collection(client: QdrantClient, collection_name: str, recreate: bool = False) -> None:
    indexes = [
        ("article_number", qm.PayloadSchemaType.INTEGER),
        ("article_suffix", qm.PayloadSchemaType.KEYWORD),
        ("tags", qm.PayloadSchemaType.KEYWORD),
        ("status", qm.PayloadSchemaType.KEYWORD),
        ("law_number", qm.PayloadSchemaType.KEYWORD),
        ("article_key", qm.PayloadSchemaType.KEYWORD),
        ("geographic_phenomena", qm.PayloadSchemaType.KEYWORD),
        *_LEGAL_METADATA_INDEXES,
    ]
    ensure_collection(
        client,
        collection_name,
        recreate,
        payload_indexes=indexes,
        created_message="Collection '{collection}' creee avec vecteurs dense+bm25 et index payload.",
        existing_message="Collection '{collection}' deja existante, ajout des nouveaux points.",
    )
    ensure_payload_indexes(client, collection_name, _LEGAL_METADATA_INDEXES)


def index_finance(folder: str = ".", recreate: bool = False) -> None:
    pdf_files = sorted(glob.glob(os.path.join(folder, "*.pdf")))
    if not pdf_files:
        print(f"Aucun PDF trouve dans {folder}")
        return

    print(f"PDF detectes : {pdf_files}")
    client = get_qdrant_client()

    payloads_by_year: Dict[Optional[int], List[Dict[str, Any]]] = defaultdict(list)
    for pdf_path in pdf_files:
        print(f"\n--- Traitement de {pdf_path} ---")
        payloads = build_finance_payloads_from_pdf(Path(pdf_path))
        print(f"  -> {len(payloads)} chunks extraits")
        for payload in payloads:
            payloads_by_year[payload["fiscal_year"]].append(payload)

    if not payloads_by_year:
        print("Aucun article detecte. Verifiez le format des PDF.")
        return

    total_chunks = sum(len(values) for values in payloads_by_year.values())
    print(f"\nTotal chunks a indexer : {total_chunks} sur {len(payloads_by_year)} annee(s) fiscale(s)")

    for fiscal_year, year_payloads in sorted(payloads_by_year.items(), key=lambda item: (item[0] is None, item[0])):
        collection_name = get_collection_name(fiscal_year)
        print(
            f"\n=== Annee fiscale {fiscal_year or '(inconnue)'} -> collection '{collection_name}' ({len(year_payloads)} chunks) ==="
        )
        ensure_finance_collection(client, collection_name, recreate=recreate)
        indexed = index_payloads(client, year_payloads, collection_name)
        count = client.count(collection_name).count
        print(f"Termine pour {fiscal_year or '(inconnue)'}. La collection '{collection_name}' contient maintenant {count} points.")


# -----------------------------------------------------------------------------
# Investment law pipeline
# -----------------------------------------------------------------------------
def investment_law_build_search_text(payload: Dict[str, Any]) -> str:
    return build_search_text(payload)


def truncate_article_text(text: str) -> tuple[str, bool]:
    if len(text) <= MAX_STORED_ARTICLE_CHARS:
        return text, False
    return (
        text[:MAX_STORED_ARTICLE_CHARS] + "\n[...texte tronque - voir le texte officiel pour le detail complet...]",
        True,
    )


def build_investment_law_metadata(source_file: str) -> Dict[str, Any]:
    return {
        "source_file": source_file,
        "document_type": INVESTMENT_LAW_DOCUMENT_TYPE,
        "family": INVESTMENT_LAW_FAMILY,
        "law_number": INVESTMENT_LAW_NUMBER,
        "law_date": INVESTMENT_LAW_DATE,
        "law_title": INVESTMENT_LAW_TITLE,
        "year": INVESTMENT_LAW_YEAR,
        "title": INVESTMENT_LAW_TITLE,
    }


def build_investment_law_point_payload(article: Dict[str, Any], law_meta: Dict[str, Any]) -> Dict[str, Any]:
    full_text, truncated = truncate_article_text(article["body"])
    article_tags = build_article_tags(article.get("theme", ""), article["body"])
    article_label = normalize_article_label(article["article_label"])
    article_number = extract_article_number(article_label)
    article_key = f"investment_{law_meta['law_number']}_{article_label}"
    point_key = make_point_key("INVESTMENT", article_label, 1, year=law_meta["year"])

    raw: Dict[str, Any] = {
        "source_file": law_meta["source_file"],
        "document_type": law_meta["document_type"],
        "family": law_meta["family"],
        "title": law_meta["title"],
        "law_number": law_meta["law_number"],
        "law_date": law_meta["law_date"],
        "law_title": law_meta["law_title"],
        "year": law_meta["year"],
        "article_label": article_label,
        "article_number": article_number,
        "article_key": article_key,
        "chapter": article.get("chapter"),
        "section": article.get("section"),
        "theme": article.get("theme", ""),
        "status": detect_status(article["body"]),
        "references": extract_references(article["body"]),
        "links_to_articles": extract_article_links(article["body"]),
        "summary": generate_summary(article["body"]),
        "chunk_index": 0,
        "chunk_total": 1,
        "truncated": truncated,
        "word_count": len(full_text.split()),
        "chunk_length": len(full_text),
        "full_article_text": full_text,
    }
    return finalize_chunk_payload(
        raw,
        chunk_text=full_text,
        article_tags=article_tags,
        legal_domain="investment",
        point_key=point_key,
        title=law_meta["law_title"],
        collection=INVESTMENT_LAW_COLLECTION,
    )


def investment_law_chunk_article_text(text: str) -> List[str]:
    text = text.strip()
    if not text:
        return []
    return [text]


def build_investment_law_payloads_from_pdf(pdf_path: Path) -> List[Dict[str, Any]]:
    source_file = pdf_path.name
    raw_text = extract_full_text(str(pdf_path))
    text = clean_text(raw_text)
    law_meta = build_investment_law_metadata(source_file)

    articles = split_into_articles(text)
    check_article_sequence(articles, source_file)

    payloads: List[Dict[str, Any]] = []
    for article in articles:
        if len(article["body"]) < 15:
            continue
        article_chunks = investment_law_chunk_article_text(article["body"])
        if not article_chunks:
            continue
        payloads.append(build_investment_law_point_payload(article, law_meta))
    return payloads


def ensure_investment_law_collection(client: QdrantClient, collection_name: str = INVESTMENT_LAW_COLLECTION, recreate: bool = False) -> None:
    indexes = [
        ("document_type", qm.PayloadSchemaType.KEYWORD),
        ("family", qm.PayloadSchemaType.KEYWORD),
        ("law_number", qm.PayloadSchemaType.KEYWORD),
        ("law_title", qm.PayloadSchemaType.KEYWORD),
        ("year", qm.PayloadSchemaType.INTEGER),
        ("article_number", qm.PayloadSchemaType.INTEGER),
        ("article_key", qm.PayloadSchemaType.KEYWORD),
        ("tags", qm.PayloadSchemaType.KEYWORD),
        ("geographic_phenomena", qm.PayloadSchemaType.KEYWORD),
        *_LEGAL_METADATA_INDEXES,
    ]
    ensure_collection(
        client,
        collection_name,
        recreate,
        payload_indexes=indexes,
        created_message="Collection '{collection}' creee (dense + bm25 + index payload).",
        existing_message="Collection '{collection}' deja existante, ajout des points.",
    )
    ensure_payload_indexes(client, collection_name, _LEGAL_METADATA_INDEXES)


def index_investment_law(pdf: str = INVESTMENT_LAW_DEFAULT_PDF, recreate: bool = False, collection: str = INVESTMENT_LAW_COLLECTION) -> None:
    pdf_path = Path(pdf)
    print(f"Chargement : {pdf_path.resolve()}")
    if not pdf_path.is_file():
        print(f"Erreur : fichier PDF introuvable : {pdf_path}", file=sys.stderr)
        return

    try:
        payloads = build_investment_law_payloads_from_pdf(pdf_path)
    except Exception as exc:
        print(f"Erreur pendant l'extraction : {exc}", file=sys.stderr)
        return

    print(f"Loi : {INVESTMENT_LAW_TITLE}")
    print(f"Articles valides : {len(payloads)}")

    client = get_qdrant_client()
    ensure_investment_law_collection(client, collection_name=collection, recreate=recreate)
    indexed = index_payloads(client, payloads, collection)
    total = client.count(collection).count
    print(f"\nTermine. {indexed} article(s) indexes. La collection '{collection}' contient {total} point(s).")


# -----------------------------------------------------------------------------
# Investment decrets pipeline
# -----------------------------------------------------------------------------
def resolve_input_folder(folder_arg: Optional[str]) -> Path:
    if folder_arg:
        return Path(folder_arg)
    for candidate in INVESTMENT_DECRETS_DEFAULT_FOLDERS:
        path = Path(candidate)
        if path.exists():
            return path
    return Path(INVESTMENT_DECRETS_DEFAULT_FOLDERS[0])


def extract_decret_tags(text: str) -> List[str]:
    """Tags chunk-level via taxonomie unifiée (Phase 3)."""
    from tag_utils import extract_chunk_tags

    return extract_chunk_tags(text)


def extract_document_number(text: str, filename: str) -> str:
    filename_match = re.search(r"decret[_\-\. ]*(\d{4})[_\-\. ]*(\d+)?", filename, re.IGNORECASE)
    if filename_match:
        year = filename_match.group(1)
        number = filename_match.group(2)
        if number:
            return f"{year}-{number}"
        return year

    content_match = re.search(r"(?:decret(?:\s+gouvernemental)?)\s*n[°o]?\s*(\d{4})\s*-\s*(\d+)", text, re.IGNORECASE)
    if content_match:
        return f"{content_match.group(1)}-{content_match.group(2)}"

    year_match = re.search(r"\b(20\d{2})\b", filename)
    if year_match:
        return year_match.group(1)
    return "inconnu"


def extract_document_title(text: str, document_number: str) -> str:
    if document_number != "inconnu":
        pattern = rf"(?:decret(?:\s+gouvernemental)?)\s*n[°o]?\s*{re.escape(document_number)}[^\n,]*,\s*(?:relatif(?:\s+à|\s+aux)?\s+)(.+)"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip()

    fallback = re.search(r"relatif(?:\s+à|\s+aux)?\s+(.+)", text, re.IGNORECASE)
    if fallback:
        return re.sub(r"\s+", " ", fallback.group(1)).strip()

    return f"Décret n° {document_number}"


def investment_decrets_build_search_text(payload: Dict[str, Any]) -> str:
    return build_search_text(payload)


def build_investment_decrets_point_payload(article: Dict[str, Any], document_meta: Dict[str, Any]) -> Dict[str, Any]:
    full_text, truncated = truncate_article_text(article["body"])
    article_tags = build_article_tags(article.get("theme", ""), article["body"])
    article_label = normalize_article_label(article["article_label"])
    article_number = extract_article_number(article_label)
    point_key = make_point_key(
        f"DEC{document_meta['document_number'].replace('-', '_')}",
        article_label,
        1,
        year=document_meta.get("year"),
    )

    raw: Dict[str, Any] = {
        "document_type": INVESTMENT_DECRETS_DOCUMENT_TYPE,
        "family": INVESTMENT_DECRETS_FAMILY,
        "document_number": document_meta["document_number"],
        "document_title": document_meta["document_title"],
        "year": document_meta["year"],
        "article_label": article_label,
        "article_number": article_number,
        "article_key": f"DEC{document_meta['year']}_{document_meta['document_number'].replace('-', '_')}_ART{article_number or 0}",
        "title": document_meta["document_title"],
        "chapter": article.get("chapter"),
        "theme": article.get("theme", ""),
        "source_file": document_meta["source_file"],
        "status": detect_status(article["body"]),
        "references": extract_references(article["body"]),
        "links_to_articles": extract_article_links(article["body"]),
        "summary": generate_summary(article["body"]),
        "chunk_index": 0,
        "chunk_total": 1,
        "truncated": truncated,
        "word_count": len(full_text.split()),
        "chunk_length": len(full_text),
        "full_article_text": full_text,
    }
    return finalize_chunk_payload(
        raw,
        chunk_text=full_text,
        article_tags=article_tags,
        legal_domain="investment",
        point_key=point_key,
        title=document_meta["document_title"],
        collection=INVESTMENT_DECRETS_COLLECTION,
    )


def investment_decrets_chunk_article_text(text: str) -> List[str]:
    text = text.strip()
    if not text:
        return []
    return [text]


def build_investment_decrets_payloads_from_pdf(pdf_path: Path) -> List[Dict[str, Any]]:
    source_file = pdf_path.name
    raw_text = extract_full_text(str(pdf_path))
    text = clean_text(raw_text)

    document_number = extract_document_number(text, source_file)
    document_title = extract_document_title(text, document_number)
    year = int(document_number[:4]) if document_number and document_number[:4].isdigit() else None
    document_meta = {
        "source_file": source_file,
        "document_number": document_number,
        "document_title": document_title,
        "year": year,
    }

    articles = split_into_articles(text)
    check_article_sequence(articles, source_file)

    payloads: List[Dict[str, Any]] = []
    for article in articles:
        if len(article["body"]) < 15:
            continue
        article_chunks = investment_decrets_chunk_article_text(article["body"])
        if not article_chunks:
            continue
        payloads.append(build_investment_decrets_point_payload(article, document_meta))
    return payloads


def ensure_investment_decrets_collection(client: QdrantClient, collection_name: str = INVESTMENT_DECRETS_COLLECTION, recreate: bool = False) -> None:
    indexes = [
        ("document_type", qm.PayloadSchemaType.KEYWORD),
        ("family", qm.PayloadSchemaType.KEYWORD),
        ("document_number", qm.PayloadSchemaType.KEYWORD),
        ("year", qm.PayloadSchemaType.INTEGER),
        ("article_number", qm.PayloadSchemaType.INTEGER),
        ("article_key", qm.PayloadSchemaType.KEYWORD),
        ("tags", qm.PayloadSchemaType.KEYWORD),
        ("geographic_phenomena", qm.PayloadSchemaType.KEYWORD),
        *_LEGAL_METADATA_INDEXES,
    ]
    ensure_collection(
        client,
        collection_name,
        recreate,
        payload_indexes=indexes,
        created_message="Collection '{collection}' creee (dense + bm25 + index payload).",
        existing_message="Collection '{collection}' deja existante, ajout des points.",
    )
    ensure_payload_indexes(client, collection_name, _LEGAL_METADATA_INDEXES)


def index_investment_decrets(
    folder: Optional[str] = None,
    pdf: Optional[str] = None,
    recreate: bool = False,
    collection: str = INVESTMENT_DECRETS_COLLECTION,
) -> None:
    if pdf:
        pdf_paths = [Path(pdf)]
    else:
        folder_path = resolve_input_folder(folder)
        print(f"Dossier : {folder_path.resolve()}")
        pdf_paths = sorted(folder_path.glob("*.pdf"))
        if not pdf_paths:
            print("Aucun PDF trouve dans le dossier fourni.", file=sys.stderr)
            return

    client = get_qdrant_client()
    ensure_investment_decrets_collection(client, collection_name=collection, recreate=recreate)

    total_payloads = 0
    for pdf_path in pdf_paths:
        if not pdf_path.is_file():
            print(f"Fichier introuvable : {pdf_path}", file=sys.stderr)
            continue

        print(f"Traitement : {pdf_path.name}")
        payloads = build_investment_decrets_payloads_from_pdf(pdf_path)
        if not payloads:
            print("  Aucun article valide extrait.")
            continue

        indexed = index_payloads(client, payloads, collection)
        total_payloads += indexed
        print(f"  Indexes : {indexed} article(s)")

    total = client.count(collection).count
    print(f"\nTermine. {total_payloads} article(s) indexes. Collection '{collection}' : {total} point(s).")


# -----------------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------------
def index_company_code_entry(
    pdf: str = COMPANY_CODE_DEFAULT_PDF,
    recreate: bool = False,
    force: bool = False,
    collection: str = COMPANY_CODE_COLLECTION,
) -> None:
    """Délègue à ``index_company_code.py`` (même pipeline BGE-M3 + BM25)."""
    from index_company_code import index_company_code as _index_company_code

    _index_company_code(
        pdf=pdf,
        recreate=recreate,
        force=force,
        collection=collection,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Unified Qdrant indexer")
    parser.add_argument(
        "--type",
        choices=[
            "finance",
            "investment_law",
            "investment_decrets",
            "company_code",
            "all",
        ],
        default="all",
        help="Type of indexing to run",
    )
    parser.add_argument("--folder", default=".", help="Folder containing PDF files")
    parser.add_argument("--pdf", default=None, help="Single PDF file to index for investment pipelines")
    parser.add_argument("--recreate", action="store_true", help="Recreate the target collection(s)")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force reindex even if the target collection already exists",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="Override the target collection name for investment pipelines",
    )
    args = parser.parse_args()

    if args.type == "finance":
        index_finance(folder=args.folder, recreate=args.recreate)
        return

    if args.type == "investment_law":
        index_investment_law(
            pdf=args.pdf or INVESTMENT_LAW_DEFAULT_PDF,
            recreate=args.recreate,
            collection=args.collection or INVESTMENT_LAW_COLLECTION,
        )
        return

    if args.type == "investment_decrets":
        index_investment_decrets(
            folder=None if args.folder == "." else args.folder,
            pdf=args.pdf,
            recreate=args.recreate,
            collection=args.collection or INVESTMENT_DECRETS_COLLECTION,
        )
        return

    if args.type == "company_code":
        index_company_code_entry(
            pdf=args.pdf or COMPANY_CODE_DEFAULT_PDF,
            recreate=args.recreate,
            force=args.force,
            collection=args.collection or COMPANY_CODE_COLLECTION,
        )
        return

    index_finance(folder=args.folder, recreate=args.recreate)
    index_investment_law(
        pdf=args.pdf or INVESTMENT_LAW_DEFAULT_PDF,
        recreate=args.recreate,
        collection=args.collection or INVESTMENT_LAW_COLLECTION,
    )
    index_investment_decrets(
        folder=None if args.folder == "." else args.folder,
        pdf=None,
        recreate=args.recreate,
        collection=args.collection or INVESTMENT_DECRETS_COLLECTION,
    )
    index_company_code_entry(
        pdf=args.pdf or COMPANY_CODE_DEFAULT_PDF,
        recreate=args.recreate,
        force=args.force,
        collection=args.collection or COMPANY_CODE_COLLECTION,
    )


if __name__ == "__main__":
    main()