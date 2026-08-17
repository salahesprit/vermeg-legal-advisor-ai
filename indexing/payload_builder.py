"""Construction unifiée des payloads Qdrant (search_text, IDs stables, métadonnées).

Phase 5 — format search_text :
  [LEGAL_DOMAIN] [YEAR] [ARTICLE] [LEGAL_TOPIC] [BENEFICIARY] [ENTITY_TYPE]
  [SECTOR] [TAGS] [TITLE] [CHUNK_TEXT]

Phase 6 — identifiants stables via UUID v5 (reproductibles à la réindexation).

Phase 7 — schéma payload canonique : finalize_chunk_payload est le seul
endroit qui produit le payload Qdrant final (mêmes clés / mêmes types).
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional, Sequence

from indexing.geo_enrichment import enrich_payload_with_geography
from indexing.legal_taxonomy import (
    derive_legal_topic,
    extract_article_tags,
    extract_chunk_tags,
    extract_legal_metadata,
)

_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c9")  # URL namespace

# ---------------------------------------------------------------------------
# Canonical schema — every Qdrant payload has exactly these keys, same types.
# Domain-specific extras are listed too (always present, None when unused)
# so collections stay uniform while remaining backward-compatible.
# ---------------------------------------------------------------------------
CANONICAL_PAYLOAD_KEYS: tuple[str, ...] = (
    # Core identity / document
    "collection",
    "document_type",
    "source_file",
    "title",
    "year",
    "fiscal_year",
    "law_number",
    "law_date",
    "law_title",
    "family",
    "document_number",
    "number",
    # Article
    "article",
    "article_label",
    "article_number",
    "article_key",
    "article_suffix",
    "article_title",
    # Structure
    "chapter",
    "section",
    "book",
    "theme",
    "summary",
    "status",
    "references",
    "links_to_articles",
    # Chunk body
    "chunk_text",
    "text",
    "full_article_text",
    "chunk_index",
    "chunk_total",
    "word_count",
    "chunk_length",
    "truncated",
    # Taxonomy / legal metadata (owned by finalize)
    "tags",
    "article_tags",
    "legal_domain",
    "legal_topic",
    "beneficiary_type",
    "employment_status",
    "entity_type",
    "sector",
    "advantage_type",
    "search_text",
    # Stable IDs
    "point_key",
    "point_id",
    # Geography (always present; empty when N/A)
    "geographic_phenomena",
    "geographic_phenomena_labels",
    "geographic_phenomena_details",
    # Domain extras (always present for schema uniformity)
    "domain",
    "category",
    "keywords",
    "topic",
    "topics",
    "chunk_id",
    "company_type",
    "legal_theme",
    "persons",
    "entities",
    "procedure_type",
    "procedure_step",
    "administrative_action",
    "authority",
    "required_document",
    "deadline",
    "condition",
    "legal_basis",
    "law_name",
    "document_title",
)


def _slug_part(value: Any) -> str:
    text = str(value or "").strip()
    text = re.sub(r"[^\w\-]+", "_", text, flags=re.UNICODE)
    text = re.sub(r"_+", "_", text).strip("_")
    return text[:80] if text else ""


def make_point_key(
    collection_prefix: str,
    article_label: str,
    chunk_index: int,
    *,
    year: Optional[Any] = None,
    document_number: Optional[str] = None,
) -> str:
    """Clé lisible humainement, ex. ``LF2025_ART15_CHUNK02``."""
    prefix = _slug_part(collection_prefix).upper()
    art = _slug_part(article_label).upper().replace("ARTICLE", "ART")
    if not art.startswith("ART"):
        art = f"ART{art}" if art.isdigit() else art
    year_part = str(year) if year else ""
    doc_part = _slug_part(document_number) if document_number else ""
    base = "_".join(p for p in (prefix, year_part or doc_part, art, f"CHUNK{chunk_index:02d}") if p)
    return base


def make_stable_point_id(point_key: str) -> str:
    """UUID v5 déterministe à partir de la clé lisible."""
    return str(uuid.uuid5(_NAMESPACE, f"tn-legal:{point_key}"))


def build_search_text(payload: Dict[str, Any]) -> str:
    """Construit search_text sans summary ni theme bruité (Phase 5)."""
    parts = [
        f"[LEGAL_DOMAIN:{payload.get('legal_domain') or ''}]",
        f"[YEAR:{payload.get('year') or payload.get('fiscal_year') or ''}]",
        f"[ARTICLE:{payload.get('article_label') or payload.get('article') or ''}]",
        f"[LEGAL_TOPIC:{payload.get('legal_topic') or ''}]",
        f"[BENEFICIARY:{payload.get('beneficiary_type') or ''}]",
        f"[ENTITY:{payload.get('entity_type') or ''}]",
        f"[SECTOR:{payload.get('sector') or ''}]",
        f"[TAGS:{', '.join(payload.get('tags') or [])}]",
        f"[TITLE:{payload.get('title') or payload.get('law_title') or ''}]",
        payload.get("chunk_text") or payload.get("text") or "",
    ]
    return " ".join(p for p in parts if p and not p.endswith(":]"))


def _as_optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _as_optional_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    text = str(value).strip()
    if not text:
        return None
    # "Art. 15" / "Article 15" → 15
    match = re.search(r"(\d+)", text)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def _as_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple, set)):
        out: List[str] = []
        for item in value:
            s = _as_optional_str(item)
            if s:
                out.append(s)
        return out
    return []


def _normalize_article_label(raw: Dict[str, Any]) -> Optional[str]:
    label = _as_optional_str(raw.get("article_label"))
    if label:
        return label
    article = raw.get("article")
    if isinstance(article, int):
        return f"Art. {article}"
    return _as_optional_str(article)


def _normalize_article_string(article_label: Optional[str], article_number: Optional[int]) -> Optional[str]:
    """Canonical ``article`` field: always a string (or None), never an int."""
    if article_label:
        label = article_label.strip()
        if label.lower().startswith("art"):
            # Prefer readable "Article N…" form when label is Art./Article
            return label.replace("Art.", "Article").replace("Art ", "Article ")
        return label
    if article_number is not None:
        return f"Article {article_number}"
    return None


def _normalize_source_file(raw: Dict[str, Any]) -> Optional[str]:
    return _as_optional_str(raw.get("source_file")) or _as_optional_str(raw.get("source"))


def _empty_canonical_payload() -> Dict[str, Any]:
    """Skeleton with every canonical key set to a typed null/empty default."""
    list_fields = {
        "references",
        "links_to_articles",
        "tags",
        "article_tags",
        "geographic_phenomena",
        "geographic_phenomena_labels",
        "geographic_phenomena_details",
        "keywords",
        "topics",
        "persons",
        "entities",
    }
    int_fields = {
        "year",
        "fiscal_year",
        "article_number",
        "chunk_index",
        "chunk_total",
        "word_count",
        "chunk_length",
    }
    bool_fields = {"truncated"}
    payload: Dict[str, Any] = {}
    for key in CANONICAL_PAYLOAD_KEYS:
        if key in list_fields:
            payload[key] = []
        elif key in int_fields:
            payload[key] = None
        elif key in bool_fields:
            payload[key] = False
        else:
            payload[key] = None
    return payload


def finalize_chunk_payload(
    raw: Dict[str, Any],
    *,
    chunk_text: str,
    article_tags: Sequence[str],
    legal_domain: str,
    point_key: str,
    title: Optional[str] = None,
    collection: Optional[str] = None,
    apply_geography: bool = True,
) -> Dict[str, Any]:
    """Construit le payload Qdrant canonique à partir d'informations brutes.

    Les indexeurs ne doivent passer que des faits extraits. Les types, tags,
    search_text et métadonnées juridiques sont produits ici uniquement.
    """
    raw = raw or {}
    body = (chunk_text or "").strip()

    article_label = _normalize_article_label(raw)
    article_number = _as_optional_int(raw.get("article_number"))
    if article_number is None:
        article_number = _as_optional_int(article_label)
    article = _normalize_article_string(article_label, article_number)

    year = _as_optional_int(raw.get("year"))
    fiscal_year = _as_optional_int(raw.get("fiscal_year"))
    if year is None and fiscal_year is not None:
        year = fiscal_year

    tags = extract_chunk_tags(body)
    art_tags = sorted(set(_as_str_list(list(article_tags or []))))
    meta = extract_legal_metadata(body, legal_domain=legal_domain)
    legal_topic = derive_legal_topic(tags) or derive_legal_topic(art_tags)

    resolved_title = (
        _as_optional_str(raw.get("title"))
        or _as_optional_str(title)
        or _as_optional_str(raw.get("law_title"))
        or _as_optional_str(raw.get("document_title"))
    )
    source_file = _normalize_source_file(raw)
    resolved_collection = _as_optional_str(collection) or _as_optional_str(raw.get("collection"))

    references = _as_str_list(raw.get("references"))
    links = _as_str_list(raw.get("links_to_articles"))

    chunk_index = _as_optional_int(raw.get("chunk_index"))
    if chunk_index is None:
        chunk_index = 0
    chunk_total = _as_optional_int(raw.get("chunk_total"))
    if chunk_total is None:
        chunk_total = 1

    payload = _empty_canonical_payload()

    # --- core identity ---
    payload["collection"] = resolved_collection
    payload["document_type"] = _as_optional_str(raw.get("document_type"))
    payload["source_file"] = source_file
    payload["title"] = resolved_title
    payload["year"] = year
    payload["fiscal_year"] = fiscal_year
    payload["law_number"] = _as_optional_str(raw.get("law_number"))
    payload["law_date"] = _as_optional_str(raw.get("law_date"))
    payload["law_title"] = _as_optional_str(raw.get("law_title")) or _as_optional_str(raw.get("law_name"))
    payload["family"] = _as_optional_str(raw.get("family"))
    payload["document_number"] = _as_optional_str(raw.get("document_number"))
    payload["number"] = _as_optional_str(raw.get("number")) or _as_optional_str(raw.get("document_number"))

    # --- article (typed) ---
    payload["article"] = article
    payload["article_label"] = article_label
    payload["article_number"] = article_number
    payload["article_key"] = _as_optional_str(raw.get("article_key"))
    payload["article_suffix"] = _as_optional_str(raw.get("article_suffix"))
    payload["article_title"] = _as_optional_str(raw.get("article_title"))

    # --- structure ---
    payload["chapter"] = _as_optional_str(raw.get("chapter"))
    payload["section"] = _as_optional_str(raw.get("section"))
    payload["book"] = _as_optional_str(raw.get("book"))
    payload["theme"] = _as_optional_str(raw.get("theme"))
    payload["summary"] = _as_optional_str(raw.get("summary"))
    payload["status"] = _as_optional_str(raw.get("status"))
    payload["references"] = references
    payload["links_to_articles"] = links

    # --- chunk body (owned here) ---
    payload["chunk_text"] = body
    payload["text"] = body
    payload["full_article_text"] = _as_optional_str(raw.get("full_article_text"))
    payload["chunk_index"] = chunk_index
    payload["chunk_total"] = chunk_total
    payload["word_count"] = _as_optional_int(raw.get("word_count"))
    if payload["word_count"] is None:
        payload["word_count"] = len(body.split()) if body else 0
    payload["chunk_length"] = _as_optional_int(raw.get("chunk_length"))
    if payload["chunk_length"] is None:
        payload["chunk_length"] = len(body)
    payload["truncated"] = bool(raw.get("truncated", False))

    # --- taxonomy / legal metadata (owned here) ---
    payload["tags"] = tags
    payload["article_tags"] = art_tags
    payload["legal_domain"] = meta.get("legal_domain")
    payload["legal_topic"] = legal_topic
    payload["beneficiary_type"] = meta.get("beneficiary_type")
    payload["employment_status"] = meta.get("employment_status")
    payload["entity_type"] = meta.get("entity_type")
    payload["sector"] = meta.get("sector")
    payload["advantage_type"] = meta.get("advantage_type")

    # --- IDs ---
    payload["point_key"] = point_key
    payload["point_id"] = make_stable_point_id(point_key)

    # --- domain extras (uniform keys; None/[] when unused) ---
    payload["domain"] = _as_optional_str(raw.get("domain"))
    payload["category"] = _as_optional_str(raw.get("category"))
    payload["keywords"] = _as_str_list(raw.get("keywords"))
    payload["topic"] = _as_optional_str(raw.get("topic"))
    payload["topics"] = _as_str_list(raw.get("topics"))
    payload["chunk_id"] = _as_optional_str(raw.get("chunk_id"))
    payload["company_type"] = _as_optional_str(raw.get("company_type"))
    payload["legal_theme"] = _as_optional_str(raw.get("legal_theme"))
    payload["persons"] = _as_str_list(raw.get("persons"))
    payload["entities"] = _as_str_list(raw.get("entities"))
    payload["procedure_type"] = _as_optional_str(raw.get("procedure_type"))
    payload["procedure_step"] = _as_optional_str(raw.get("procedure_step"))
    payload["administrative_action"] = _as_optional_str(raw.get("administrative_action"))
    payload["authority"] = _as_optional_str(raw.get("authority"))
    payload["required_document"] = _as_optional_str(raw.get("required_document"))
    payload["deadline"] = _as_optional_str(raw.get("deadline"))
    payload["condition"] = _as_optional_str(raw.get("condition"))
    payload["legal_basis"] = _as_optional_str(raw.get("legal_basis"))
    payload["law_name"] = _as_optional_str(raw.get("law_name")) or payload["law_title"]
    payload["document_title"] = _as_optional_str(raw.get("document_title"))

    # Geography after core fields exist (enricher reads title / article_label)
    if apply_geography and legal_domain != "exchange":
        payload = enrich_payload_with_geography(payload, body)
    else:
        payload["geographic_phenomena"] = []
        payload["geographic_phenomena_labels"] = []
        payload["geographic_phenomena_details"] = []

    payload["search_text"] = build_search_text(payload)

    # Guarantee exact key set (drop any accidental extras, fill missing)
    final = _empty_canonical_payload()
    for key in CANONICAL_PAYLOAD_KEYS:
        if key in payload:
            final[key] = payload[key]
    return final


def build_article_tags(theme: str, body: str) -> List[str]:
    """Tags agrégés article — champ ``article_tags`` uniquement."""
    return extract_article_tags(theme, body)
