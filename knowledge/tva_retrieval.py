"""Retrieval / rerank ciblés — questions TVA (taux, produits, régime)."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional

_TVA_Q_RE = re.compile(
    r"(?:"
    r"\btva\b|"
    r"taxe\s+sur\s+la\s+valeur\s+ajout[ée]e|"
    r"taux\s+(?:de\s+)?tva|"
    r"taux\s+r[ée]duit"
    r")",
    re.I,
)

_TVA_RATE_Q_RE = re.compile(
    r"(?:"
    r"taux\s+r[ée]duit|"
    r"taux\s+(?:de\s+)?(?:la\s+)?tva|"
    r"produits?.{0,40}(?:tva|taux)|"
    r"(?:tva|taxe).{0,40}produits?|"
    r"(?:7|12|13|18|19)\s*%|"
    r"r[ée]gime\s+(?:de\s+)?tva"
    r")",
    re.I,
)

_TVA_IN_CHUNK_RE = re.compile(
    r"(?:"
    r"\btva\b|"
    r"taxe\s+sur\s+la\s+valeur\s+ajout[ée]e|"
    r"code\s+de\s+la\s+taxe\s+sur\s+la\s+valeur"
    r")",
    re.I,
)

# Strict : vraiment un taux / réduction de taux TVA (pas un délai « réduit à 21 jours »)
_TVA_RATE_IN_CHUNK_RE = re.compile(
    r"(?:"
    r"taux\s+(?:de\s+)?(?:la\s+)?taxe\s+sur\s+la\s+valeur|"
    r"taux\s+(?:de\s+)?tva|"
    r"r[ée]duit\s+[àa]\s+\d+\s*%.{0,120}(?:taxe\s+sur\s+la\s+valeur|\btva\b)|"
    r"(?:taxe\s+sur\s+la\s+valeur|\btva\b).{0,120}r[ée]duit\s+[àa]\s+\d+\s*%"
    r")",
    re.I,
)

_CUSTOMS_ONLY_RE = re.compile(
    r"(?:"
    r"droits?\s+de\s+douane|"
    r"tarif\s+(?:des\s+)?droits?\s+de\s+douane|"
    r"droit\s+de\s+consommation|"
    r"tarif\s+autonome"
    r")",
    re.I,
)

_TVA_SUB_QUERIES: tuple[str, ...] = (
    "TVA taxe sur la valeur ajoutée taux",
    "taux de TVA produits loi de finances",
    "Est réduit le taux de la taxe sur la valeur ajoutée",
    "code de la taxe sur la valeur ajoutée taux",
)

_TVA_RATE_SUB_QUERIES: tuple[str, ...] = (
    "Est réduit à 7% le taux de la taxe sur la valeur ajoutée",
    "taux réduit de la taxe sur la valeur ajoutée produits",
    "produits bénéficiant d'un taux réduit de TVA",
)

_EQUIPMENT_TVA_SUB_QUERIES: tuple[str, ...] = (
    "exonération TVA équipements industriels loi de finances",
    "suspension taxe sur la valeur ajoutée investissement industriel",
    "TVA importation équipements machines industrielles",
)

_PRIORITY_RATE_SUB_QUERIES: tuple[str, ...] = (
    "Est réduit à 7% le taux de la taxe sur la valeur ajoutée",
    "Est réduit le taux de la taxe sur la valeur ajoutée produits",
)

_SUPPLEMENT_RRF_FLOOR = 0.04
_LEXICAL_RATE_RE = re.compile(
    r"r[ée]duit\s+[àa]\s+\d+\s*%.{0,120}taxe\s+sur\s+la\s+valeur|"
    r"taux\s+(?:de\s+)?(?:la\s+)?taxe\s+sur\s+la\s+valeur.{0,80}r[ée]duit",
    re.I,
)


def is_tva_question(question: str) -> bool:
    return bool(_TVA_Q_RE.search(question or ""))


def is_tva_rate_question(question: str) -> bool:
    q = question or ""
    if not is_tva_question(q) and not re.search(r"taux\s+r[ée]duit", q, re.I):
        return False
    return bool(_TVA_RATE_Q_RE.search(q))


def chunk_mentions_tva(text: str) -> bool:
    return bool(_TVA_IN_CHUNK_RE.search(text or ""))


def chunk_mentions_tva_rate(text: str) -> bool:
    return bool(_TVA_RATE_IN_CHUNK_RE.search(text or ""))


def chunk_is_customs_without_tva(text: str) -> bool:
    t = text or ""
    return bool(_CUSTOMS_ONLY_RE.search(t)) and not chunk_mentions_tva(t)


def tva_sub_queries(question: str) -> List[str]:
    """Sous-requêtes embedding selon le type de question TVA (max 6)."""
    q = (question or "").strip()
    subs: List[str] = [q] if q else []
    if is_tva_rate_question(q):
        subs.extend(_TVA_RATE_SUB_QUERIES)
        subs.extend(_TVA_SUB_QUERIES[:2])
    elif re.search(r"[ée]quipement|industriel|machine|suspension|exon[ée]ration", q, re.I):
        subs.extend(_EQUIPMENT_TVA_SUB_QUERIES)
        subs.extend(_TVA_SUB_QUERIES[:2])
    else:
        subs.extend(_TVA_SUB_QUERIES)
        if re.search(r"exon[ée]ration|suspension|[ée]quipement", q, re.I):
            subs.extend(_EQUIPMENT_TVA_SUB_QUERIES[:2])
    seen: set = set()
    out: List[str] = []
    for sq in subs:
        key = re.sub(r"\s+", " ", sq.casefold()).strip()
        if key and key not in seen:
            seen.add(key)
            out.append(sq)
        if len(out) >= 6:
            break
    return out


def tva_embedding_bits(question: str) -> List[str]:
    bits = [
        (question or "").strip(),
        "TVA taxe sur la valeur ajoutée",
        "taux de TVA",
        "code de la taxe sur la valeur ajoutée",
    ]
    if is_tva_rate_question(question):
        bits.extend(
            [
                "taux réduit TVA",
                "Est réduit le taux de la taxe sur la valeur ajoutée",
                "produits soumis à un taux de TVA",
                "7% taxe sur la valeur ajoutée",
            ]
        )
    if re.search(r"exon[ée]ration|suspension|[ée]quipement", question or "", re.I):
        bits.append("exonération suspension TVA équipements")
    return list(dict.fromkeys(b for b in bits if b))


def tva_rerank_query(question: str) -> str:
    base = (question or "").strip()
    extra = "TVA taxe sur la valeur ajoutée taux"
    if is_tva_rate_question(question):
        extra += " taux réduit produits Est réduit à"
    return f"{base} {extra}".strip()


def _candidate_key(c: Dict[str, Any]) -> str:
    return str(
        c.get("point_id")
        or c.get("id")
        or f"{c.get('_collection')}|{c.get('article_number')}|{(c.get('chunk_text') or '')[:80]}"
    )


def scroll_tva_rate_chunks(
    client: Any,
    collections: List[str],
    *,
    max_hits: int = 12,
) -> List[Dict[str, Any]]:
    """Filet lexical : scroll Qdrant pour « réduit à X% … taxe sur la valeur »."""
    out: List[Dict[str, Any]] = []
    for col in collections or []:
        if not str(col).startswith("lois_finances_tn"):
            continue
        offset = None
        scanned = 0
        while scanned < 800 and len(out) < max_hits:
            try:
                pts, offset = client.scroll(
                    collection_name=col,
                    limit=100,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
            except Exception:
                break
            if not pts:
                break
            scanned += len(pts)
            for p in pts:
                pl = dict(p.payload or {})
                text = pl.get("chunk_text") or pl.get("full_article_text") or ""
                if not _LEXICAL_RATE_RE.search(text):
                    continue
                pl["point_id"] = str(p.id)
                pl["_collection"] = col
                pl["rrf_score"] = _SUPPLEMENT_RRF_FLOOR + 0.01
                out.append(pl)
                if len(out) >= max_hits:
                    break
            if offset is None:
                break
    return out


def supplement_tva_rate_candidates(
    candidates: List[Dict[str, Any]],
    *,
    question: str,
    retrieve_fn: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
    client: Any = None,
    collections: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Force l'inclusion de chunks « taux réduit TVA » s'ils manquent du pool."""
    if not is_tva_rate_question(question):
        return candidates

    existing = {_candidate_key(c) for c in candidates}
    has_rate = any(chunk_mentions_tva_rate(c.get("chunk_text") or "") for c in candidates)

    extra: List[Dict[str, Any]] = []

    if not has_rate and retrieve_fn is not None:
        for sq in _PRIORITY_RATE_SUB_QUERIES:
            try:
                hits = retrieve_fn(sq) or []
            except Exception:
                hits = []
            for h in hits:
                text = h.get("chunk_text") or ""
                if not chunk_mentions_tva_rate(text):
                    continue
                key = _candidate_key(h)
                if key in existing:
                    continue
                clone = dict(h)
                clone["rrf_score"] = max(
                    float(clone.get("rrf_score") or 0.0), _SUPPLEMENT_RRF_FLOOR
                )
                extra.append(clone)
                existing.add(key)

    still_missing = not has_rate and not any(
        chunk_mentions_tva_rate(c.get("chunk_text") or "") for c in extra
    )
    if still_missing and client is not None:
        for h in scroll_tva_rate_chunks(client, list(collections or [])):
            key = _candidate_key(h)
            if key in existing:
                continue
            extra.append(h)
            existing.add(key)

    if not extra:
        return candidates
    merged = list(candidates) + extra
    merged.sort(key=lambda x: float(x.get("rrf_score") or 0.0), reverse=True)
    return merged[: max(len(candidates), 50)]


def apply_tva_rerank_adjustment(
    chunks: List[Dict[str, Any]],
    *,
    question: str,
) -> List[Dict[str, Any]]:
    """Boost lexical TVA ; pénalise les chunks douane sans TVA."""
    if not chunks or not is_tva_question(question):
        return chunks

    rate_q = is_tva_rate_question(question)
    adjusted: List[Dict[str, Any]] = []
    for c in chunks:
        score = float(c.get("rerank_score") or c.get("final_score") or 0.0)
        text = " ".join(
            str(c.get(k) or "")
            for k in ("chunk_text", "full_article_text", "theme", "title")
        )
        tags = [str(t).casefold() for t in (c.get("tags") or [])]

        if chunk_is_customs_without_tva(text) and "tva" not in tags:
            score -= 0.35
        elif chunk_mentions_tva(text) or "tva" in tags:
            score += 0.12
            if rate_q and chunk_mentions_tva_rate(text):
                score += 0.35
            if rate_q and re.search(
                r"r[ée]duit\s+[àa]\s+\d+\s*%.{0,100}(?:taxe\s+sur\s+la\s+valeur|\btva\b)",
                text,
                re.I,
            ):
                score += 0.25
            if rate_q and re.search(r"suspension|cr[ée]dit\s+de\s+la\s+taxe", text, re.I):
                score -= 0.08
        elif rate_q and _CUSTOMS_ONLY_RE.search(text):
            score -= 0.25

        c = dict(c)
        c["rerank_score"] = round(max(0.0, score), 4)
        adjusted.append(c)

    adjusted.sort(key=lambda x: float(x.get("rerank_score") or 0.0), reverse=True)
    return adjusted


__all__ = [
    "apply_tva_rerank_adjustment",
    "chunk_is_customs_without_tva",
    "chunk_mentions_tva",
    "chunk_mentions_tva_rate",
    "is_tva_question",
    "is_tva_rate_question",
    "scroll_tva_rate_chunks",
    "supplement_tva_rate_candidates",
    "tva_embedding_bits",
    "tva_rerank_query",
    "tva_sub_queries",
]
