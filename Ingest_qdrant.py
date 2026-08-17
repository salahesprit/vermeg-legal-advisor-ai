#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ingest_qdrant.py
================
Ingestion des Lois de Finances tunisiennes (PDF) dans Qdrant, avec un
decoupage par ARTICLE et des metadonnees enrichies.

--------------------------------------------------------------------------
CHANGEMENTS ISSUS DE LA REVUE TECHNIQUE (RAG hybride) :
--------------------------------------------------------------------------
[HYBRID-1] Ajout d'un VECTEUR SPARSE BM25 (fastembed, modele
    "Qdrant/bm25") EN PLUS du vecteur dense (BAAI/bge-m3). Les deux sont
    stockes comme vecteurs NOMMES dans Qdrant ("dense" et "bm25"). Le
    dense seul est insuffisant sur du texte juridique tres specifique
    (numeros d'article, sigles, taux, montants) : bge-m3 lisse le sens
    et peut confondre deux articles thematiquement proches mais
    juridiquement differents. BM25 capture le match lexical exact que
    le dense rate. La fusion des deux se fait cote requete via RRF
    (voir query_assistant.py).

[HYBRID-2] Reduction drastique du seuil de chunking POUR L'EMBEDDING
    (ARTICLE_CHUNK_THRESHOLD : 2500 -> 900 caracteres). Un chunk de
    3000-5000 caracteres dilue l'embedding : plusieurs sous-sujets
    fiscaux dans un seul vecteur -> similarite cosinus floue, mauvais
    rappel. Le texte COMPLET de l'article (`full_article_text`) reste
    inchange et continue d'etre envoye au LLM via le regroupement par
    article (group_by_article) : on ne perd donc aucun contexte, on
    ameliore seulement la PRECISION du retrieval.

Le reste (parsing d'articles, chapitres/sections, liens inter-articles,
resume automatique, nettoyage de texte) est inchange par rapport a la
version fournie.
--------------------------------------------------------------------------

Placer ce script dans le MEME dossier que les PDF.

Usage:
    python ingest_qdrant.py
    python ingest_qdrant.py --recreate
    python ingest_qdrant.py --folder /path

Dependances additionnelles requises :
    pip install fastembed
"""

import os
import re
import sys
import glob
import argparse
import uuid
from collections import defaultdict
from typing import List, Dict, Optional, Tuple

import fitz  # PyMuPDF
from tqdm import tqdm
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm
from sentence_transformers import SentenceTransformer

# [HYBRID-1] Sparse BM25 via fastembed (leger, pas de dependance a
# torch pour ce modele-la). Cree la meme table de vocabulaire que celle
# utilisee cote requete (query_assistant.py) -> coherence garantie.
from fastembed import SparseTextEmbedding

from tag_utils import TAG_KEYWORDS, extract_tags_for_article
from torch_device import device_summary, resolve_torch_device

# ----------------------------------------------------------------------------
# CONFIGURATION
# ----------------------------------------------------------------------------
QDRANT_HOST = os.environ.get("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.environ.get("QDRANT_PORT", 6333))

COLLECTION_PREFIX = "lois_finances_tn"
UNKNOWN_YEAR_SUFFIX = "annee_inconnue"


def get_collection_name(fiscal_year: Optional[int]) -> str:
    suffix = str(fiscal_year) if fiscal_year else UNKNOWN_YEAR_SUFFIX
    return f"{COLLECTION_PREFIX}_{suffix}"


EMBEDDING_MODEL_NAME = "BAAI/bge-m3"
EMBEDDING_DIM = 1024

# [HYBRID-1] Nom du modele BM25 sparse (partage avec query_assistant.py).
SPARSE_MODEL_NAME = "Qdrant/bm25"

# Noms des vecteurs nommes dans Qdrant (dense + sparse cote a cote sur
# le meme point).
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "bm25"

MAX_CHUNK_CHARS = 1800
CHUNK_OVERLAP = 200

# [HYBRID-2] Seuil de decoupage juridique POUR L'EMBEDDING. Abaisse de
# 2500 a 900 : des chunks plus courts et plus mono-thematiques donnent
# un embedding plus discriminant. Le contexte complet de l'article
# (full_article_text) est conserve a part et n'est pas affecte par ce
# seuil.
ARTICLE_CHUNK_THRESHOLD = 900

MAX_STORED_ARTICLE_CHARS = 4000
SUMMARY_MAX_WORDS = 40

QDRANT_TIMEOUT = 120
UPSERT_BATCH_SIZE = 24
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 5

ARTICLE_SUFFIX = r"(?:bis|ter|quater|quinquies|sexies|septies|octies|nouveau)"
ARTICLE_START_RE = re.compile(
    r"(?:^|\n)\s*"
    r"(Article\s+premier"
    r"|Art\.?\s*\d+"
    r"(?:\s*" + ARTICLE_SUFFIX + r"|\s*\(" + ARTICLE_SUFFIX + r"\))?"
    r")\s*(?:[\-–—:\.]\s*|(?=[A-ZÀ-Ý]))",
    re.IGNORECASE,
)

ARTICLE_SUFFIX_RE = re.compile(
    r"\b" + ARTICLE_SUFFIX + r"\b|\(" + ARTICLE_SUFFIX + r"\)",
    re.IGNORECASE,
)

ANNEXE_RE = re.compile(r"(?:^|\n)\s*ANNEXE(?:S)?\b", re.IGNORECASE)

HEADING_RE = re.compile(
    r"(?:^|\n)\s*(LIVRE|TITRE|CHAPITRE|SECTION)\s+([^\n]{1,150})",
    re.IGNORECASE,
)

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
_PAGE_NUMBER_LINE_RE = re.compile(
    r"^\s*(?:page\s*\d+(?:\s*/\s*\d+)?|\d+\s*/\s*\d+|-\s*\d+\s*-)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_HEADER_FOOTER_LINE_RE = re.compile(
    r"^\s*(?:Journal Officiel(?:\s+de\s+la\s+R[ée]publique\s+Tunisienne)?.*"
    r"|J\.?\s*O\.?\s*R\.?\s*T\.?.*"
    r"|T[ée]l[ée]charg[ée]\s+.*)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    cleaned = _CONTROL_CHARS_RE.sub("", text)
    cleaned = _HEADER_FOOTER_LINE_RE.sub("", cleaned)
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


def detect_law_metadata(text: str, filename: str) -> Dict:
    meta = {"law_number": None, "law_date": None, "fiscal_year": None, "title": None}

    m = LAW_HEADER_RE.search(text)
    if m:
        meta["law_number"] = m.group(1).strip()
        meta["law_date"] = m.group(2).strip()
        meta["fiscal_year"] = int(m.group(3))
        meta["title"] = re.sub(r"\s+", " ", m.group(0)).strip()

    fm = FILENAME_RE.search(filename)
    if fm:
        law_year, law_num = fm.group(1), fm.group(2)
        if not meta["law_number"]:
            meta["law_number"] = f"{law_year}-{law_num}"
        if not meta["fiscal_year"]:
            meta["fiscal_year"] = int(law_year) + 1

    if not meta["title"]:
        if meta["law_number"] and meta["fiscal_year"]:
            meta["title"] = (
                f"Loi n {meta['law_number']} portant loi de finances "
                f"pour l'annee {meta['fiscal_year']}"
            )
        elif meta["fiscal_year"]:
            meta["title"] = f"Loi de finances {meta['fiscal_year']}"

    return meta


def extract_headings(text: str) -> List[Tuple[int, str, str]]:
    headings = []
    for m in HEADING_RE.finditer(text):
        level = m.group(1).upper()
        label = re.sub(r"\s+", " ", m.group(2)).strip()
        headings.append((m.start(), level, label))
    return headings


def split_into_articles(text: str) -> List[Dict]:
    annexe_match = ANNEXE_RE.search(text)
    main_text = text[: annexe_match.start()] if annexe_match else text

    headings = extract_headings(main_text)
    matches = list(ARTICLE_START_RE.finditer(main_text))
    articles = []

    current_chapter: Optional[str] = None
    current_section: Optional[str] = None
    heading_idx = 0

    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(main_text)
        article_label = m.group(1).strip()
        body = main_text[m.end():end].strip()

        while heading_idx < len(headings) and headings[heading_idx][0] < start:
            level, label = headings[heading_idx][1], headings[heading_idx][2]
            if level in ("LIVRE", "TITRE", "CHAPITRE"):
                current_chapter = f"{level} {label}".strip()
                current_section = None
            elif level == "SECTION":
                current_section = f"SECTION {label}".strip()
            heading_idx += 1

        preceding_start = matches[i - 1].end() if i > 0 else 0
        preceding_text = main_text[preceding_start:start]

        theme_lines = []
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

        articles.append({
            "article_label": normalize_article_label(article_label),
            "theme": theme[:300],
            "body": body,
            "chapter": current_chapter,
            "section": current_section,
        })

    return articles


def normalize_article_label(label: str) -> str:
    label = label.strip()
    if label.lower().startswith("article premier"):
        return "Art. 1"
    return re.sub(r"\s+", " ", label)


def extract_article_number(label: str) -> Optional[int]:
    m = re.search(r"(\d+)", label)
    return int(m.group(1)) if m else None


def extract_article_suffix(label: str) -> Optional[str]:
    m = ARTICLE_SUFFIX_RE.search(label)
    if not m:
        return None
    return m.group(0).strip("()").lower()


def extract_references(text: str) -> List[str]:
    """Extrait les références à des textes juridiques (lois, décrets, décrets-lois)."""
    refs = set()
    
    # Lois : "loi n° 2016-71"
    for m in re.finditer(r"loi\s+n[°o]\s?[\d\-]+", text, re.IGNORECASE):
        refs.add(re.sub(r"\s+", " ", m.group(0)))
    
    # Décrets-lois : "décret-loi n° 2011-88"
    for m in re.finditer(r"d[ée]cret-loi\s+n[°o]\s?[\d\-]+", text, re.IGNORECASE):
        refs.add(re.sub(r"\s+", " ", m.group(0)))
    
    # Décrets gouvernementaux : "décret gouvernemental n° 2017-388"
    for m in re.finditer(r"d[ée]cret\s+gouvernemental\s+n[°o]\s?[\d\-]+", text, re.IGNORECASE):
        refs.add(re.sub(r"\s+", " ", m.group(0)))
    
    # Décrets simples : "décret n° 2013-561"
    for m in re.finditer(r"d[ée]cret\s+n[°o]\s?[\d\-]+", text, re.IGNORECASE):
        refs.add(re.sub(r"\s+", " ", m.group(0)))
    
    # Arrêtés : "arrêté du ... n° ..."
    for m in re.finditer(r"arr[êe]t[ée]\s+(?:du\s+[\w\s]+\s+)?n[°o]\s?[\d\-]+", text, re.IGNORECASE):
        refs.add(re.sub(r"\s+", " ", m.group(0)))
    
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


def extract_article_links(text: str) -> List[Dict]:
    links = []
    for m in ARTICLE_REF_RE.finditer(text):
        if m.group(1):
            links.append({"article": m.group(1), "loi": None})
        elif m.group(2):
            links.append({"article": m.group(2), "loi": m.group(3)})
    seen = set()
    unique = []
    for l in links:
        key = (l["article"], l["loi"])
        if key not in seen:
            seen.add(key)
            unique.append(l)
    return unique


def check_article_sequence(articles: List[Dict], source_file: str) -> None:
    numbers = []
    for art in articles:
        n = extract_article_number(art["article_label"])
        suffix = extract_article_suffix(art["article_label"])
        if n is not None and suffix is None:
            numbers.append(n)

    gaps = []
    for prev, curr in zip(numbers, numbers[1:]):
        if curr - prev > 1:
            gaps.append((prev, curr))

    if gaps:
        print(
            f"  [!] {source_file} : {len(gaps)} rupture(s) de numerotation d'articles "
            f"detectee(s) (ex: {gaps[:5]}). Verifiez que ces articles n'ont pas ete "
            f"fusionnes par erreur dans l'article precedent (voir ARTICLE_START_RE).",
            file=sys.stderr,
        )


_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[\.;:!?])\s+(?=[A-ZÀ-Ý0-9«\"'(])")
_LIST_MARKER_RE = re.compile(r"^([-•*]|\d+[\.\)]|\(?[a-zA-Z]\)|\(?[ivxlcdmIVXLCDM]+\))\s")
_TABULAR_LINE_RE = re.compile(r"\s{3,}|\t")


def split_into_sentences(text: str) -> List[str]:
    sentences = _SENTENCE_BOUNDARY_RE.split(text.strip())
    return [s.strip() for s in sentences if s.strip()]


def split_into_paragraphs(text: str) -> List[str]:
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


def is_table_like(paragraph: str) -> bool:
    lines = [l for l in paragraph.split("\n") if l.strip()]
    if len(lines) < 2:
        return False
    tabular_lines = sum(1 for l in lines if _TABULAR_LINE_RE.search(l))
    return (tabular_lines / len(lines)) >= 0.5


def chunk_article_text(text: str, threshold: int = ARTICLE_CHUNK_THRESHOLD) -> List[str]:
    text = text.strip()
    if len(text) <= threshold:
        return [text]

    paragraphs = split_into_paragraphs(text)

    expanded_paragraphs: List[str] = []
    for para in paragraphs:
        if len(para) <= threshold or is_table_like(para):
            expanded_paragraphs.append(para)
            continue

        sentences = split_into_sentences(para)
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

    for para in expanded_paragraphs:
        para_len = len(para) + 2

        if current_chunk and (current_len + para_len) > threshold:
            chunks.append("\n\n".join(current_chunk))
            overlap_para = current_chunk[-1]
            overlap_len = len(overlap_para) + 2

            if overlap_len + para_len <= threshold * 1.2:
                current_chunk = [overlap_para, para]
                current_len = overlap_len + para_len
            else:
                current_chunk = [para]
                current_len = para_len
        else:
            current_chunk.append(para)
            current_len += para_len

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    return chunks if chunks else [text]


def chunk_long_text(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> List[str]:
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

    paragraphs = split_into_paragraphs(text)
    first_paragraph = paragraphs[0] if paragraphs else text

    sentences = split_into_sentences(first_paragraph)
    summary_source = sentences[0] if sentences else first_paragraph

    words = summary_source.split()
    if len(words) > max_words:
        summary_source = " ".join(words[:max_words]) + "..."

    return summary_source.strip()


def build_points_for_pdf(pdf_path: str) -> List[Dict]:
    filename = os.path.basename(pdf_path)
    raw_text = extract_full_text(pdf_path)
    text = clean_text(raw_text)
    law_meta = detect_law_metadata(text, filename)
    articles = split_into_articles(text)

    check_article_sequence(articles, filename)

    points = []
    for art in articles:
        if len(art["body"]) < 15:
            continue

        article_number = extract_article_number(art["article_label"])
        article_suffix = extract_article_suffix(art["article_label"])
        tags = extract_tags_for_article(art["theme"], art["body"])
        references = extract_references(art["body"])
        status = detect_status(art["body"])
        links = extract_article_links(art["body"])
        summary = generate_summary(art["body"])

        sub_chunks = chunk_article_text(art["body"])

        full_text_for_payload = art["body"]
        truncated = len(full_text_for_payload) > MAX_STORED_ARTICLE_CHARS
        if truncated:
            full_text_for_payload = (
                full_text_for_payload[:MAX_STORED_ARTICLE_CHARS]
                + "\n[...texte tronque, tableau/article volumineux - voir le JORT pour le detail complet...]"
            )

        article_key = f"{law_meta['fiscal_year']}_{law_meta['law_number']}_{art['article_label']}"

        for idx, sub_text in enumerate(sub_chunks):
            payload = {
                "source_file": filename,
                "title": law_meta["title"],
                "law_number": law_meta["law_number"],
                "law_date": law_meta["law_date"],
                "fiscal_year": law_meta["fiscal_year"],
                "article_label": art["article_label"],
                "article_number": article_number,
                "article_suffix": article_suffix,
                "article_key": article_key,
                "chapter": art["chapter"],
                "section": art["section"],
                "theme": art["theme"],
                "summary": summary,
                "status": status,
                "tags": tags,
                "references": references,
                "links_to_articles": links,
                "chunk_index": idx,
                "chunk_total": len(sub_chunks),
                "truncated": truncated,
                "word_count": len(sub_text.split()),
                "chunk_length": len(sub_text),
                "full_article_text": full_text_for_payload,
                "chunk_text": sub_text,
            }
            payload["search_text"] = build_search_text(payload)
            points.append(payload)

    return points


def build_search_text(payload: Dict) -> str:
    parts = [
        payload.get("title") or "",
        f"Annee fiscale {payload['fiscal_year']}" if payload.get("fiscal_year") else "",
        f"Loi n {payload['law_number']}" if payload.get("law_number") else "",
        payload.get("article_label") or "",
        payload.get("chapter") or "",
        payload.get("section") or "",
        payload.get("theme") or "",
        ", ".join(payload.get("tags", [])) if payload.get("tags") else "",
        payload.get("summary") or "",
        payload.get("chunk_text") or "",
    ]
    return " | ".join(p for p in parts if p)


def get_dense_embedding_text(payload: Dict) -> str:
    return f"passage: {payload['search_text']}"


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
        return QdrantClient(
            host=QDRANT_HOST,
            port=QDRANT_PORT,
            timeout=QDRANT_TIMEOUT,
            check_compatibility=False,
        )


def upsert_with_retry(client: QdrantClient, collection_name: str, points: List[qm.PointStruct],
                       max_retries: int = MAX_RETRIES):
    import time as _time

    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            client.upsert(collection_name=collection_name, points=points)
            return
        except Exception as e:
            last_error = e
            wait = RETRY_BACKOFF_SECONDS * attempt
            print(f"  [!] Echec batch (tentative {attempt}/{max_retries}) : {e!r} -> nouvelle tentative dans {wait}s")
            _time.sleep(wait)
    raise RuntimeError(f"Echec definitif de l'upsert apres {max_retries} tentatives") from last_error


def ensure_collection(client: QdrantClient, collection_name: str, recreate: bool = False):
    """
    [HYBRID-1] Cree la collection avec DEUX vecteurs nommes sur chaque
    point : "dense" (bge-m3, 1024 dims, cosine) et "bm25" (sparse, IDF
    modifie). Les index payload keyword restent identiques. C'est cette
    double vectorisation qui permet la fusion RRF cote requete.
    """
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
                SPARSE_VECTOR_NAME: qm.SparseVectorParams(
                    modifier=qm.Modifier.IDF,
                ),
            },
        )
        for field, schema in [
            ("article_number", qm.PayloadSchemaType.INTEGER),
            ("article_suffix", qm.PayloadSchemaType.KEYWORD),
            ("tags", qm.PayloadSchemaType.KEYWORD),
            ("status", qm.PayloadSchemaType.KEYWORD),
            ("law_number", qm.PayloadSchemaType.KEYWORD),
            ("article_key", qm.PayloadSchemaType.KEYWORD),
        ]:
            client.create_payload_index(collection_name, field_name=field, field_schema=schema)

        print(f"Collection '{collection_name}' creee avec vecteurs dense+bm25 et index payload.")
    else:
        print(f"Collection '{collection_name}' deja existante, ajout des nouveaux points.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", default=".", help="Dossier contenant les PDF (defaut: dossier courant)")
    parser.add_argument("--recreate", action="store_true",
                         help="Recree depuis zero la/les collection(s) Qdrant correspondant aux PDF traites")
    args = parser.parse_args()

    pdf_files = sorted(glob.glob(os.path.join(args.folder, "*.pdf")))
    if not pdf_files:
        print(f"Aucun PDF trouve dans {args.folder}")
        return

    print(f"PDF detectes : {pdf_files}")

    client = get_qdrant_client()

    print(f"Chargement du modele d'embedding dense '{EMBEDDING_MODEL_NAME}'...")
    device = resolve_torch_device()
    print(f"[device] Indexation embeddings : {device_summary()}")
    dense_model = SentenceTransformer(EMBEDDING_MODEL_NAME, device=device)

    print(f"Chargement du modele sparse BM25 '{SPARSE_MODEL_NAME}'...")
    sparse_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)

    payloads_by_year: Dict[Optional[int], List[Dict]] = defaultdict(list)
    for pdf_path in pdf_files:
        print(f"\n--- Traitement de {pdf_path} ---")
        payloads = build_points_for_pdf(pdf_path)
        print(f"  -> {len(payloads)} chunks extraits")
        for p in payloads:
            payloads_by_year[p["fiscal_year"]].append(p)

    if not payloads_by_year:
        print("Aucun article detecte. Verifiez le format des PDF.")
        return

    total_chunks = sum(len(v) for v in payloads_by_year.values())
    print(f"\nTotal chunks a indexer : {total_chunks} sur {len(payloads_by_year)} annee(s) fiscale(s)")

    for fiscal_year, year_payloads in sorted(payloads_by_year.items(), key=lambda kv: (kv[0] is None, kv[0])):
        collection_name = get_collection_name(fiscal_year)
        print(f"\n=== Annee fiscale {fiscal_year or '(inconnue)'} -> collection '{collection_name}' "
              f"({len(year_payloads)} chunks) ===")

        ensure_collection(client, collection_name, recreate=args.recreate)

        texts_to_embed = [get_dense_embedding_text(p) for p in year_payloads]
        print("Calcul des embeddings denses (bge-m3)...")
        dense_vectors = dense_model.encode(texts_to_embed, show_progress_bar=True, normalize_embeddings=True)

        print("Calcul des embeddings sparses (bm25)...")
        # fastembed attend du texte brut (pas de prefixe "passage:").
        sparse_texts = [p["search_text"] for p in year_payloads]
        sparse_vectors = list(sparse_model.embed(sparse_texts))

        print("Envoi vers Qdrant...")
        for i in tqdm(range(0, len(year_payloads), UPSERT_BATCH_SIZE)):
            batch_payloads = year_payloads[i:i + UPSERT_BATCH_SIZE]
            batch_dense = dense_vectors[i:i + UPSERT_BATCH_SIZE]
            batch_sparse = sparse_vectors[i:i + UPSERT_BATCH_SIZE]
            points = [
                qm.PointStruct(
                    id=str(uuid.uuid4()),
                    vector={
                        DENSE_VECTOR_NAME: dvec.tolist(),
                        SPARSE_VECTOR_NAME: qm.SparseVector(
                            indices=svec.indices.tolist(),
                            values=svec.values.tolist(),
                        ),
                    },
                    payload=payload,
                )
                for payload, dvec, svec in zip(batch_payloads, batch_dense, batch_sparse)
            ]
            upsert_with_retry(client, collection_name, points)

        count = client.count(collection_name).count
        print(f"Termine pour {fiscal_year or '(inconnue)'}. La collection '{collection_name}' "
              f"contient maintenant {count} points.")


if __name__ == "__main__":
    main()