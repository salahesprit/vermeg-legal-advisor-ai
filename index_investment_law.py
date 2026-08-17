#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Indexation directe de la Loi tunisienne de l'investissement (Loi n°2016-71)
dans Qdrant local.

Pipeline :
PDF -> extraction des articles -> chunking (1 article = 1 chunk) -> embeddings -> Qdrant
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List

from fastembed import SparseTextEmbedding
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

from torch_device import device_summary, resolve_torch_device

from Ingest_qdrant import (
    DENSE_VECTOR_NAME,
    EMBEDDING_DIM,
    EMBEDDING_MODEL_NAME,
    MAX_RETRIES,
    MAX_STORED_ARTICLE_CHARS,
    SPARSE_MODEL_NAME,
    SPARSE_VECTOR_NAME,
    UPSERT_BATCH_SIZE,
    check_article_sequence,
    chunk_article_text,
    clean_text,
    detect_status,
    extract_article_links,
    extract_article_number,
    extract_full_text,
    extract_references,
    generate_summary,
    get_dense_embedding_text,
    get_qdrant_client,
    normalize_article_label,
    split_into_articles,
    upsert_with_retry,
)
from tag_utils import extract_tags_for_article

# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
COLLECTION_NAME = "investment_law"
DOCUMENT_TYPE = "law"
FAMILY = "investment"
LAW_NUMBER = "2016-71"
LAW_DATE = "30 septembre 2016"
LAW_TITLE = "Loi de l'investissement"
YEAR = 2016
DEFAULT_PDF_PATH = "tn080fr.pdf"


def build_search_text(payload: Dict[str, Any]) -> str:
    """Texte utilise pour l'embedding BM25 et la construction du passage dense."""
    parts = [
        payload.get("law_title") or payload.get("title") or "",
        payload.get("document_type") or "",
        payload.get("family") or "",
        f"Loi n {payload['law_number']}" if payload.get("law_number") else "",
        payload.get("article_label") or "",
        payload.get("chapter") or "",
        payload.get("section") or "",
        payload.get("theme") or "",
        ", ".join(payload.get("tags", [])) if payload.get("tags") else "",
        payload.get("chunk_text") or "",
    ]
    return " | ".join(part for part in parts if part)


def truncate_article_text(text: str) -> tuple[str, bool]:
    """Tronque le texte si necessaire pour le stockage du payload."""
    if len(text) <= MAX_STORED_ARTICLE_CHARS:
        return text, False
    truncated = (
        text[:MAX_STORED_ARTICLE_CHARS]
        + "\n[...texte tronque - voir le texte officiel pour le detail complet...]"
    )
    return truncated, True


def build_law_metadata(source_file: str) -> Dict[str, Any]:
    """Retourne les metadonnees fixes demandees pour cette loi."""
    return {
        "source_file": source_file,
        "document_type": DOCUMENT_TYPE,
        "family": FAMILY,
        "law_number": LAW_NUMBER,
        "law_date": LAW_DATE,
        "law_title": LAW_TITLE,
        "year": YEAR,
        "title": LAW_TITLE,
    }


def build_point_payload(article: Dict[str, Any], law_meta: Dict[str, Any]) -> Dict[str, Any]:
    """Construit un payload Qdrant pour un article, avec 1 article = 1 chunk."""
    full_text, truncated = truncate_article_text(article["body"])
    tags = extract_tags_for_article(article.get("theme", ""), article["body"])
    article_label = normalize_article_label(article["article_label"])
    article_number = extract_article_number(article_label)
    article_key = f"investment_{law_meta['law_number']}_{article_label}"

    payload: Dict[str, Any] = {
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
        "tags": tags,
        "references": extract_references(article["body"]),
        "links_to_articles": extract_article_links(article["body"]),
        "summary": generate_summary(article["body"]),
        "chunk_index": 0,
        "chunk_total": 1,
        "truncated": truncated,
        "word_count": len(full_text.split()),
        "chunk_length": len(full_text),
        "full_article_text": full_text,
        "chunk_text": full_text,
    }
    payload["search_text"] = build_search_text(payload)
    return payload


def build_payloads_from_pdf(pdf_path: Path) -> List[Dict[str, Any]]:
    """Construit la liste des payloads a partir du PDF de la loi."""
    source_file = pdf_path.name
    raw_text = extract_full_text(str(pdf_path))
    text = clean_text(raw_text)
    law_meta = build_law_metadata(source_file)

    articles = split_into_articles(text)
    check_article_sequence(articles, source_file)

    payloads: List[Dict[str, Any]] = []
    for article in articles:
        if len(article["body"]) < 15:
            continue

        # Un chunk unique par article pour respecter la regle demandee.
        article_chunks = chunk_article_text(article["body"], threshold=len(article["body"]) + 1)
        if len(article_chunks) != 1:
            continue

        payloads.append(build_point_payload(article, law_meta))

    return payloads


# ----------------------------------------------------------------------------
# Qdrant
# ----------------------------------------------------------------------------
def ensure_investment_collection(
    client: QdrantClient,
    collection_name: str = COLLECTION_NAME,
    recreate: bool = False,
) -> None:
    """Cree la collection investment_law si necessaire (dense + bm25)."""
    exists = client.collection_exists(collection_name)
    if exists and recreate:
        client.delete_collection(collection_name)
        exists = False

    if not exists:
        client.create_collection(
            collection_name=collection_name,
            vectors_config={
                DENSE_VECTOR_NAME: qm.VectorParams(
                    size=EMBEDDING_DIM,
                    distance=qm.Distance.COSINE,
                ),
            },
            sparse_vectors_config={
                SPARSE_VECTOR_NAME: qm.SparseVectorParams(
                    modifier=qm.Modifier.IDF,
                ),
            },
        )
        for field, schema in [
            ("document_type", qm.PayloadSchemaType.KEYWORD),
            ("family", qm.PayloadSchemaType.KEYWORD),
            ("law_number", qm.PayloadSchemaType.KEYWORD),
            ("law_title", qm.PayloadSchemaType.KEYWORD),
            ("year", qm.PayloadSchemaType.INTEGER),
            ("article_number", qm.PayloadSchemaType.INTEGER),
            ("article_key", qm.PayloadSchemaType.KEYWORD),
            ("tags", qm.PayloadSchemaType.KEYWORD),
        ]:
            client.create_payload_index(
                collection_name,
                field_name=field,
                field_schema=schema,
            )
        print(f"Collection '{collection_name}' creee (dense + bm25 + index payload).")
    else:
        print(f"Collection '{collection_name}' deja existante, ajout des points.")


def index_payloads(
    client: QdrantClient,
    payloads: List[Dict[str, Any]],
    collection_name: str = COLLECTION_NAME,
    batch_size: int = UPSERT_BATCH_SIZE,
) -> int:
    """Calcule les embeddings et indexe les articles par batch."""
    device = resolve_torch_device()
    print(f"[device] Indexation embeddings : {device_summary()}")
    dense_model = SentenceTransformer(EMBEDDING_MODEL_NAME, device=device)
    sparse_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)

    texts_dense = [get_dense_embedding_text(payload) for payload in payloads]
    texts_sparse = [payload["search_text"] for payload in payloads]

    print(f"Calcul des embeddings denses ({EMBEDDING_MODEL_NAME})...")
    dense_vectors = dense_model.encode(
        texts_dense,
        show_progress_bar=True,
        normalize_embeddings=True,
    )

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
                id=str(uuid.uuid4()),
                vector={
                    DENSE_VECTOR_NAME: dense_vec.tolist(),
                    SPARSE_VECTOR_NAME: qm.SparseVector(
                        indices=sparse_vec.indices.tolist(),
                        values=sparse_vec.values.tolist(),
                    ),
                },
                payload=payload,
            )
            for payload, dense_vec, sparse_vec in zip(batch_payloads, batch_dense, batch_sparse)
        ]
        upsert_with_retry(client, collection_name, points)
        indexed += len(points)

    return indexed


# ----------------------------------------------------------------------------
# Point d'entree
# ----------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexe la Loi tunisienne de l'investissement (2016-71) dans Qdrant.",
    )
    parser.add_argument(
        "--pdf",
        default=DEFAULT_PDF_PATH,
        help=f"Chemin vers le fichier PDF de la loi (defaut : {DEFAULT_PDF_PATH})",
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Recree la collection investment_law depuis zero",
    )
    parser.add_argument(
        "--collection",
        default=COLLECTION_NAME,
        help=f"Nom de la collection Qdrant (defaut : {COLLECTION_NAME})",
    )
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    print(f"Chargement : {pdf_path.resolve()}")

    if not pdf_path.is_file():
        print(f"Erreur : fichier PDF introuvable : {pdf_path}", file=sys.stderr)
        sys.exit(1)

    try:
        payloads = build_payloads_from_pdf(pdf_path)
    except Exception as exc:
        print(f"Erreur pendant l'extraction : {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"Loi : {LAW_TITLE}")
    print(f"Articles valides : {len(payloads)}")

    client = get_qdrant_client()
    ensure_investment_collection(client, collection_name=args.collection, recreate=args.recreate)

    indexed = index_payloads(client, payloads, collection_name=args.collection)
    total = client.count(args.collection).count

    print(
        f"\nTermine. {indexed} article(s) indexes. "
        f"La collection '{args.collection}' contient {total} point(s)."
    )


if __name__ == "__main__":
    main()
