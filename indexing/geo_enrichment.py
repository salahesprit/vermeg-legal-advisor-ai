"""Enrichissement géographique des payloads Qdrant à l'indexation."""

from __future__ import annotations

from typing import Any, Dict, List

from knowledge.phenomenon_extractor import extract_phenomena_from_text


def enrich_payload_with_geography(payload: Dict[str, Any], text: str) -> Dict[str, Any]:
    """Ajoute les phénomènes géographiques détectés dans le payload."""
    document = payload.get("law_title") or payload.get("title") or payload.get("source_file") or ""
    article_label = payload.get("article_label") or ""
    reference = f"{document} {article_label}".strip()

    phenomena = extract_phenomena_from_text(
        text,
        source_reference=reference,
        source_document=document,
        source_article=article_label,
    )

    payload["geographic_phenomena"] = [p["phenomenon_id"] for p in phenomena]
    payload["geographic_phenomena_labels"] = [p["phenomenon"] for p in phenomena]
    if phenomena:
        payload["geographic_phenomena_details"] = [
            {
                "phenomenon_id": p["phenomenon_id"],
                "phenomenon": p["phenomenon"],
                "category": p["category"],
                "matched_keyword": p["matched_keyword"],
            }
            for p in phenomena
        ]
    else:
        payload["geographic_phenomena_details"] = []

    return payload
