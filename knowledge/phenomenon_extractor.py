"""Extraction de phénomènes géographiques depuis des textes juridiques (règles, sans ML)."""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

TAXONOMY_PATH = Path(__file__).resolve().parent / "phenomenon_taxonomy.json"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


@lru_cache(maxsize=1)
def load_taxonomy(taxonomy_path: str = str(TAXONOMY_PATH)) -> Dict[str, Any]:
    path = Path(taxonomy_path)
    if not path.exists():
        raise FileNotFoundError(f"Taxonomie introuvable : {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _compile_patterns(taxonomy: Dict[str, Any]) -> List[Dict[str, Any]]:
    patterns: List[Dict[str, Any]] = []
    for category, cat_data in taxonomy.get("categories", {}).items():
        for phen_id, phen_data in cat_data.get("phenomena", {}).items():
            label = phen_data.get("label", phen_id)
            for keyword in phen_data.get("keywords", []):
                normalized = _normalize(keyword)
                patterns.append(
                    {
                        "phenomenon_id": phen_id,
                        "phenomenon": label,
                        "category": category,
                        "keyword": keyword,
                        "pattern": re.compile(
                            rf"\b{re.escape(normalized)}\b",
                            re.IGNORECASE,
                        ),
                    }
                )
    patterns.sort(key=lambda item: len(item["keyword"]), reverse=True)
    return patterns


@lru_cache(maxsize=1)
def _get_patterns() -> List[Dict[str, Any]]:
    return _compile_patterns(load_taxonomy())


def normalize_phenomenon(label: str) -> str:
    """Retourne l'identifiant canonique d'un libellé de phénomène."""
    normalized = _normalize(label)
    for item in _get_patterns():
        if _normalize(item["phenomenon"]) == normalized or _normalize(item["keyword"]) == normalized:
            return item["phenomenon_id"]
    return normalized.replace(" ", "_")


def classify_phenomenon(label: str) -> Optional[str]:
    """Retourne la catégorie d'un phénomène."""
    phen_id = normalize_phenomenon(label)
    taxonomy = load_taxonomy()
    for category, cat_data in taxonomy.get("categories", {}).items():
        if phen_id in cat_data.get("phenomena", {}):
            return category
    for item in _get_patterns():
        if item["phenomenon_id"] == phen_id or _normalize(item["phenomenon"]) == _normalize(label):
            return item["category"]
    return None


def extract_phenomena_from_text(
    text: str,
    *,
    source_reference: str = "",
    source_document: str = "",
    source_article: str = "",
) -> List[Dict[str, Any]]:
    """Extrait les phénomènes géographiques mentionnés dans un texte."""
    if not text or not text.strip():
        return []

    normalized_text = _normalize(text)
    found: Dict[str, Dict[str, Any]] = {}

    for item in _get_patterns():
        if item["pattern"].search(normalized_text):
            phen_id = item["phenomenon_id"]
            if phen_id in found:
                continue
            found[phen_id] = {
                "phenomenon_id": phen_id,
                "phenomenon": item["phenomenon"],
                "category": item["category"],
                "matched_keyword": item["keyword"],
                "source_reference": source_reference,
                "source_document": source_document,
                "source_article": source_article,
            }

    return list(found.values())


def extract_phenomena_from_articles(articles: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Extrait les phénomènes article par article."""
    by_article: Dict[str, List[Dict[str, Any]]] = {}
    for article in articles:
        article_key = (
            article.get("article_key")
            or article.get("article_label")
            or article.get("id")
            or "unknown"
        )
        document = (
            article.get("document")
            or article.get("law_title")
            or article.get("title")
            or article.get("source_file")
            or ""
        )
        article_label = article.get("article_label") or article.get("article_key") or ""
        text = article.get("chunk_text") or article.get("full_article_text") or article.get("text") or ""
        reference = f"{document} {article_label}".strip()

        phenomena = extract_phenomena_from_text(
            text,
            source_reference=reference,
            source_document=document,
            source_article=article_label,
        )
        if phenomena:
            by_article[str(article_key)] = phenomena
    return by_article


def get_unique_phenomena(phenomena_by_article: Dict[str, List[Dict[str, Any]]]) -> List[str]:
    """Retourne la liste unique des libellés de phénomènes."""
    labels: Set[str] = set()
    for phenomena in phenomena_by_article.values():
        for phen in phenomena:
            labels.add(phen["phenomenon"])
    return sorted(labels)
