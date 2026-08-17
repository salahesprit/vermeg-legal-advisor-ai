"""Modules d'indexation juridique unifiés."""

from indexing.legal_taxonomy import (
    LEGACY_TAG_ALIASES,
    TAG_EXPANSIONS,
    TAG_FUZZY_KEYWORDS,
    extract_chunk_tags,
    extract_unified_tags,
    normalize_unified_tag,
    resolve_filter_tag_values,
)
from indexing.payload_builder import (
    CANONICAL_PAYLOAD_KEYS,
    build_search_text,
    finalize_chunk_payload,
    make_point_key,
    make_stable_point_id,
)

__all__ = [
    "CANONICAL_PAYLOAD_KEYS",
    "LEGACY_TAG_ALIASES",
    "TAG_EXPANSIONS",
    "TAG_FUZZY_KEYWORDS",
    "build_search_text",
    "extract_chunk_tags",
    "extract_unified_tags",
    "finalize_chunk_payload",
    "make_point_key",
    "make_stable_point_id",
    "normalize_unified_tag",
    "resolve_filter_tag_values",
]
