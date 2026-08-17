#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extrait les phénomènes géographiques depuis la loi d'investissement et les décrets.

Sources possibles (par priorité) :
1. Collections Qdrant ``investment_law`` et ``investment_decrets``
2. PDF locaux (``tn080fr.pdf`` + dossier ``decret_applicatif/``)

Sortie : ``knowledge/geographic_phenomena.csv``

Usage:
    python knowledge/extract_geographic_phenomena.py
    python knowledge/extract_geographic_phenomena.py --source pdf
    python knowledge/extract_geographic_phenomena.py --source qdrant
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge.phenomenon_extractor import extract_phenomena_from_text

KNOWLEDGE_DIR = Path(__file__).resolve().parent
OUTPUT_PATH = KNOWLEDGE_DIR / "geographic_phenomena.csv"

QDRANT_HOST = os.environ.get("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.environ.get("QDRANT_PORT", 6333))
INVESTMENT_COLLECTIONS = ("investment_law", "investment_decrets")
DEFAULT_LAW_PDF = ROOT / "tn080fr.pdf"
DEFAULT_DECRET_FOLDER = ROOT / "decret_applicatif"


def _iter_qdrant_articles(collections: Iterable[str]) -> List[Dict[str, Any]]:
    from qdrant_client import QdrantClient

    client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, timeout=60)
    articles: List[Dict[str, Any]] = []

    for collection in collections:
        if not client.collection_exists(collection):
            print(f"[WARN] Collection absente : {collection}")
            continue

        offset = None
        while True:
            points, offset = client.scroll(
                collection_name=collection,
                limit=100,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            if not points:
                break
            for point in points:
                payload = point.payload or {}
                articles.append(
                    {
                        "collection": collection,
                        "article_key": payload.get("article_key", ""),
                        "article_label": payload.get("article_label", ""),
                        "document": payload.get("law_title") or payload.get("title") or collection,
                        "law_number": payload.get("law_number", ""),
                        "decret_number": payload.get("decret_number", ""),
                        "chunk_text": payload.get("chunk_text") or payload.get("full_article_text") or "",
                        "source_file": payload.get("source_file", ""),
                    }
                )
            if offset is None:
                break

    return articles


def _iter_pdf_articles() -> List[Dict[str, Any]]:
    from index_all import (
        build_investment_law_payloads_from_pdf,
        build_investment_decrets_payloads_from_pdf,
    )

    articles: List[Dict[str, Any]] = []

    if DEFAULT_LAW_PDF.exists():
        for payload in build_investment_law_payloads_from_pdf(DEFAULT_LAW_PDF):
            articles.append(
                {
                    "collection": "investment_law",
                    "article_key": payload.get("article_key", ""),
                    "article_label": payload.get("article_label", ""),
                    "document": payload.get("law_title") or "Loi de l'investissement",
                    "law_number": payload.get("law_number", ""),
                    "chunk_text": payload.get("chunk_text", ""),
                    "source_file": payload.get("source_file", DEFAULT_LAW_PDF.name),
                }
            )
    else:
        print(f"[WARN] PDF loi introuvable : {DEFAULT_LAW_PDF}")

    if DEFAULT_DECRET_FOLDER.exists():
        for pdf_path in sorted(DEFAULT_DECRET_FOLDER.glob("*.pdf")):
            for payload in build_investment_decrets_payloads_from_pdf(pdf_path):
                articles.append(
                    {
                        "collection": "investment_decrets",
                        "article_key": payload.get("article_key", ""),
                        "article_label": payload.get("article_label", ""),
                        "document": payload.get("title") or pdf_path.stem,
                        "decret_number": payload.get("decret_number", ""),
                        "chunk_text": payload.get("chunk_text", ""),
                        "source_file": payload.get("source_file", pdf_path.name),
                    }
                )
    else:
        print(f"[WARN] Dossier décrets introuvable : {DEFAULT_DECRET_FOLDER}")

    return articles


def _build_reference(article: Dict[str, Any]) -> str:
    parts = []
    if article.get("law_number"):
        parts.append(f"Loi n°{article['law_number']}")
    if article.get("decret_number"):
        parts.append(f"Décret n°{article['decret_number']}")
    if article.get("document"):
        parts.append(str(article["document"]))
    if article.get("article_label"):
        parts.append(str(article["article_label"]))
    if article.get("source_file"):
        parts.append(str(article["source_file"]))
    return " | ".join(parts)


def extract_all(source: str) -> List[Dict[str, Any]]:
    if source == "qdrant":
        articles = _iter_qdrant_articles(INVESTMENT_COLLECTIONS)
        if not articles:
            print("[INFO] Qdrant vide ou indisponible, repli sur les PDF.")
            articles = _iter_pdf_articles()
    elif source == "pdf":
        articles = _iter_pdf_articles()
    else:
        articles = _iter_qdrant_articles(INVESTMENT_COLLECTIONS)
        if not articles:
            articles = _iter_pdf_articles()

    rows: List[Dict[str, Any]] = []
    for article in articles:
        text = article.get("chunk_text") or ""
        if len(text.strip()) < 20:
            continue
        reference = _build_reference(article)
        phenomena = extract_phenomena_from_text(
            text,
            source_reference=reference,
            source_document=article.get("document", ""),
            source_article=article.get("article_label", ""),
        )
        for phen in phenomena:
            rows.append(
                {
                    "phenomenon_id": phen["phenomenon_id"],
                    "phenomenon": phen["phenomenon"],
                    "category": phen["category"],
                    "matched_keyword": phen["matched_keyword"],
                    "source_reference": reference,
                    "source_document": phen["source_document"],
                    "source_article": phen["source_article"],
                    "source_collection": article.get("collection", ""),
                    "source_file": article.get("source_file", ""),
                }
            )
    return rows


def write_csv(rows: List[Dict[str, Any]], output_path: Path) -> None:
    fieldnames = [
        "phenomenon_id",
        "phenomenon",
        "category",
        "matched_keyword",
        "source_reference",
        "source_document",
        "source_article",
        "source_collection",
        "source_file",
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Extraction des phénomènes géographiques juridiques")
    parser.add_argument(
        "--source",
        choices=("auto", "qdrant", "pdf"),
        default="auto",
        help="Source des textes (défaut : auto = Qdrant puis PDF)",
    )
    parser.add_argument("--output", default=str(OUTPUT_PATH))
    args = parser.parse_args()

    source = "auto" if args.source == "auto" else args.source
    rows = extract_all(source)
    write_csv(rows, Path(args.output))

    unique_phenomena = sorted({row["phenomenon"] for row in rows})
    print(f"Extraction terminée : {len(rows)} occurrences, {len(unique_phenomena)} phénomènes uniques")
    print(f"Fichier écrit : {args.output}")
    if unique_phenomena:
        print("Phénomènes :", ", ".join(unique_phenomena[:15]), "..." if len(unique_phenomena) > 15 else "")


if __name__ == "__main__":
    main()
