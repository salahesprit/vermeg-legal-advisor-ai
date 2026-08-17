"""Article / collection ID normalization for gold ↔ prediction matching."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Set


_ART_RE = re.compile(
    r"\b(?:art|article)\.?\s*([0-9]+(?:\s*(?:bis|ter|quater))?|premier)\b",
    re.I,
)
_YEAR_ART_RE = re.compile(
    r"\b(20[0-9]{2})\s*[-_/]?\s*(?:art(?:icle)?\.?\s*)?([0-9]+(?:\s*(?:bis|ter|quater))?)\b",
    re.I,
)
_PLAIN_YEAR_ART = re.compile(r"^(20[0-9]{2})[-_/]([0-9]+(?:bis|ter|quater)?)$", re.I)


def normalize_whitespace(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def normalize_article_id(value: Any) -> Optional[str]:
    """Canonical gold/pred id: ``YYYY-NN`` when year known, else ``art_NN``."""
    if value is None:
        return None
    if isinstance(value, int):
        return f"art_{value}"
    if isinstance(value, dict):
        return article_id_from_payload(value)

    raw = str(value).strip()
    if not raw:
        return None
    low = normalize_whitespace(raw).replace(" ", "")

    m = _PLAIN_YEAR_ART.match(low.replace("_", "-"))
    if m:
        return f"{m.group(1)}-{m.group(2)}"

    m = _YEAR_ART_RE.search(raw)
    if m:
        return f"{m.group(1)}-{m.group(2).replace(' ', '')}"

    m = _ART_RE.search(raw)
    if m:
        tok = m.group(1).replace(" ", "_").lower()
        return f"art_{tok}"

    if re.fullmatch(r"[0-9]+(?:bis|ter|quater)?", low):
        return f"art_{low}"

    return low


def article_id_from_payload(item: Dict[str, Any]) -> Optional[str]:
    year = item.get("fiscal_year") or item.get("year")
    num = item.get("article_number")
    if num is None:
        num = item.get("article")
    if year is not None and num is not None:
        n = str(num).strip().lower().replace(" ", "")
        if re.search(r"[0-9]", n):
            # strip leading "art" if present
            n = re.sub(r"^(?:art(?:icle)?\.?)", "", n).strip("_- ")
            return f"{int(year)}-{n}"

    for key in ("article_key", "article_label", "article", "id", "point_id"):
        tok = normalize_article_id(item.get(key))
        if tok:
            return tok
    return None


def article_ids_from_payloads(items: Iterable[Dict[str, Any]]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for item in items:
        aid = article_id_from_payload(item)
        if not aid or aid in seen:
            continue
        seen.add(aid)
        out.append(aid)
    return out


def gold_id_set(entries: Iterable[Any]) -> Set[str]:
    out: Set[str] = set()
    for e in entries:
        tok = normalize_article_id(e)
        if tok:
            out.add(tok)
            # also add art_NN form for year-art gold
            m = re.match(r"^(20[0-9]{2})-(.+)$", tok)
            if m:
                out.add(f"art_{m.group(2)}")
    return out


def ids_match(predicted: str, gold: Set[str]) -> bool:
    if predicted in gold:
        return True
    m = re.match(r"^(20[0-9]{2})-(.+)$", predicted)
    if m and f"art_{m.group(2)}" in gold:
        return True
    m2 = re.match(r"^art_(.+)$", predicted)
    if m2:
        suffix = m2.group(1)
        for g in gold:
            if g.endswith(f"-{suffix}") or g == predicted:
                return True
    return False


def hit_indices(predicted: List[str], gold: Set[str]) -> List[int]:
    return [i for i, p in enumerate(predicted) if ids_match(p, gold)]
