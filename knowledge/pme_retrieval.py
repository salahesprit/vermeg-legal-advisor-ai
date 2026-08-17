"""Retrieval / rerank orientés PME — questions sur les petites et moyennes entreprises."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional

_PME_QUESTION_RE = re.compile(
    r"\bpme\b|petites?\s+et\s+moyennes?\s+entreprises?|bfpme",
    re.I,
)

_PME_CHUNK_RE = re.compile(
    r"\bpme\b|petites?\s+et\s+moyennes?\s+entreprises?|bfpme|"
    r"fonds de soutien pour les petites|promoteurs de petites",
    re.I,
)

_PME_FISCAL_QUESTION_RE = re.compile(
    r"avantages?\s+fiscaux?|mesures?\s+fiscales?|\bfiscal(?:it[ée])?\b|"
    r"exon[ée]ration|imp[ôo]t|abattement",
    re.I,
)

_PME_NEWLY_CREATED_RE = re.compile(
    r"nouvellement\s+cr[ée][ée]|nouvelle\s+entreprise|cr[ée]ation\s+d['']?entreprise|"
    r"entreprise\s+nouvellement",
    re.I,
)

_PME_FISCAL_CHUNK_RE = re.compile(
    r"(?:exon[ée]ration|abattement|r[ée]duction).{0,80}(?:imp[ôo]t|fiscal|is\b|irpp)|"
    r"(?:imp[ôo]t|fiscal).{0,80}(?:exon[ée]ration|abattement|r[ée]duction)|"
    r"franchise\s+fiscale|cr[ée]dit\s+d['']imp[ôo]t",
    re.I,
)

_PME_FINANCING_CHUNK_RE = re.compile(
    r"ligne(s)?\s+de\s+financement|cr[ée]dits?\s+(?:d['']investissement|à\s+moyen)|"
    r"prise\s+en\s+charge.{0,50}taux|augmentation\s+du\s+capital.{0,40}bfpme|"
    r"fonds\s+de\s+soutien|financement\s+des\s+petites",
    re.I,
)

_PME_FISCAL_SUB_QUERIES: tuple[str, ...] = (
    "exonération fiscale impôt petites moyennes entreprises PME",
    "avantages fiscaux PME conditions éligibilité création entreprise",
    "abattement réduction impôt sociétés petites moyennes entreprises",
    "franchise fiscale PME nouvellement créées loi de finances",
    "conditions bénéfice avantage fiscal PME",
)

_PME_FINANCING_SUB_QUERIES: tuple[str, ...] = (
    "financement crédit investissement petites moyennes entreprises",
    "BFPME fonds soutien petites moyennes entreprises",
    "régularisation promoteurs petites moyennes entreprises exonération intérêts",
    "prise en charge taux crédit PME secteur productif",
)

_PME_GENERAL_SUB_QUERIES: tuple[str, ...] = (
    "avantages fiscaux petites et moyennes entreprises PME",
    "dispositifs PME loi de finances conditions éligibilité",
)

_SUPPLEMENT_RRF_FLOOR = 0.42


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


def is_pme_beneficiary_question(question: str) -> bool:
    return bool(_PME_QUESTION_RE.search(_normalize(question)))


def is_pme_fiscal_question(question: str) -> bool:
    if not is_pme_beneficiary_question(question):
        return False
    q = _normalize(question)
    if not _PME_FISCAL_QUESTION_RE.search(q):
        return False
    if re.search(r"prime|aide|subvention|douane|cr[ée]dit\s+d['']imp[ôo]t", q):
        return False
    return True


def is_pme_newly_created_question(question: str) -> bool:
    return bool(_PME_NEWLY_CREATED_RE.search(_normalize(question)))


def chunk_mentions_pme(text: str) -> bool:
    return bool(_PME_CHUNK_RE.search(text or ""))


def chunk_mentions_pme_fiscal(text: str) -> bool:
    return bool(_PME_CHUNK_RE.search(text or "") and _PME_FISCAL_CHUNK_RE.search(text or ""))


def chunk_mentions_pme_financing(text: str) -> bool:
    return bool(_PME_CHUNK_RE.search(text or "") and _PME_FINANCING_CHUNK_RE.search(text or ""))


def article_mentions_pme(article: Dict[str, Any]) -> bool:
    theme = (article.get("theme") or "").strip()
    body = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
    combined = f"{theme}. {body}".strip()
    if chunk_mentions_pme(combined):
        return True
    tags = article.get("tags") or []
    return "pme_startups" in tags


def article_mentions_pme_fiscal(article: Dict[str, Any]) -> bool:
    theme = (article.get("theme") or "").strip()
    body = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
    return chunk_mentions_pme_fiscal(f"{theme}. {body}")


def pme_sub_queries(question: str = "") -> List[str]:
    """Sous-requêtes PME — priorité fiscale / éligibilité si la question le demande."""
    q = (question or "").strip()
    subs: List[str] = []
    if q:
        subs.append(q)
    if is_pme_fiscal_question(q):
        subs.extend(_PME_FISCAL_SUB_QUERIES)
        if is_pme_newly_created_question(q):
            subs.append(
                "PME nouvellement créées avantages fiscaux conditions éligibilité loi de finances"
            )
    else:
        subs.extend(_PME_GENERAL_SUB_QUERIES)
        subs.extend(_PME_FINANCING_SUB_QUERIES)
    seen: set = set()
    out: List[str] = []
    for sq in subs:
        key = _normalize(sq)
        if key not in seen:
            seen.add(key)
            out.append(sq)
    return out


def pme_embedding_bits(question: str) -> List[str]:
    bits = [question.strip()]
    if is_pme_fiscal_question(question):
        bits.extend(
            [
                "exonération fiscale impôt petites moyennes entreprises PME",
                "avantages fiscaux PME conditions éligibilité",
                "abattement réduction impôt sociétés PME",
            ]
        )
        if is_pme_newly_created_question(question):
            bits.append("PME nouvellement créées avantages fiscaux éligibilité")
    else:
        bits.append("avantages petites moyennes entreprises PME loi de finances")
    return list(dict.fromkeys(b for b in bits if b))


def pme_rerank_query(question: str) -> str:
    """PME lexical EXTRA for CrossEncoder / context.rerank_query.

    On the production Hybrid path, ``decompose_retrieval_query`` applies this
    once into ``RetrievalContext.rerank_query``; ``rerank_query_for_intent``
    must reuse that string and not call this helper again (P14).
    """
    q = (question or "").strip()
    if is_pme_fiscal_question(q):
        extra = (
            "petites moyennes entreprises PME exonération fiscale impôt abattement "
            "conditions éligibilité création entreprise"
        )
        if is_pme_newly_created_question(q):
            extra += " nouvellement créées"
        return f"{q} {extra}".strip()
    return (
        f"{q} petites et moyennes entreprises PME avantages fiscaux "
        "financement exonération crédit investissement"
    ).strip()


def _candidate_key(chunk: Dict[str, Any]) -> str:
    return "|".join(
        str(chunk.get(k) or "")
        for k in ("point_id", "_collection", "article_number", "article", "chunk_text")
    )[:240]


def scroll_pme_fiscal_chunks(
    client: Any,
    collections: List[str],
    *,
    max_hits: int = 8,
) -> List[Dict[str, Any]]:
    """Parcourt l'index pour des chunks PME à contenu fiscalement explicite."""
    out: List[Dict[str, Any]] = []
    for col in collections or []:
        offset = None
        while True:
            try:
                pts, offset = client.scroll(
                    col,
                    limit=100,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
            except Exception:
                break
            if not pts:
                break
            for p in pts:
                pl = dict(p.payload or {})
                text = pl.get("chunk_text") or pl.get("full_article_text") or ""
                if not chunk_mentions_pme_fiscal(text):
                    continue
                pl["point_id"] = str(p.id)
                pl["_collection"] = col
                pl["rrf_score"] = _SUPPLEMENT_RRF_FLOOR + 0.01
                out.append(pl)
                if len(out) >= max_hits:
                    return out
            if offset is None:
                break
    return out


def supplement_pme_fiscal_candidates(
    candidates: List[Dict[str, Any]],
    *,
    question: str,
    retrieve_fn: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
    client: Any = None,
    collections: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Renforce le pool avec des chunks PME fiscaux si la question le demande."""
    if not is_pme_fiscal_question(question):
        return candidates

    existing = {_candidate_key(c) for c in candidates}
    has_fiscal = any(
        chunk_mentions_pme_fiscal(c.get("chunk_text") or c.get("full_article_text") or "")
        for c in candidates
    )

    extra: List[Dict[str, Any]] = []
    if not has_fiscal and retrieve_fn is not None:
        for sq in _PME_FISCAL_SUB_QUERIES[:3]:
            try:
                hits = retrieve_fn(sq) or []
            except Exception:
                hits = []
            for h in hits:
                text = h.get("chunk_text") or h.get("full_article_text") or ""
                if not chunk_mentions_pme_fiscal(text) and not (
                    chunk_mentions_pme(text) and _PME_FISCAL_CHUNK_RE.search(text)
                ):
                    continue
                key = _candidate_key(h)
                if key in existing:
                    continue
                clone = dict(h)
                clone["rrf_score"] = max(float(clone.get("rrf_score") or 0.0), _SUPPLEMENT_RRF_FLOOR)
                extra.append(clone)
                existing.add(key)

    still_missing = not has_fiscal and not any(
        chunk_mentions_pme_fiscal(c.get("chunk_text") or "") for c in extra
    )
    if still_missing and client is not None:
        for h in scroll_pme_fiscal_chunks(client, list(collections or [])):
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


def apply_pme_rerank_adjustment(
    chunks: List[Dict[str, Any]],
    *,
    question: str,
    boost: float = 0.18,
    penalty: float = 0.38,
    mismatch_alpha: float = 0.25,
    financing_alpha: float = 0.35,
) -> List[Dict[str, Any]]:
    """Booste les chunks PME pertinents ; démotive le hors-sujet / financement pur.

    Match (PME) : boosts **additifs** inchangés (``boost``, +0.22 fiscal, +0.12
    éligibilité).

    Mismatch (non-PME) : démotion **multiplicative**
    ``score' = round(max(0, score * (1 - mismatch_alpha)), 4)`` — plus de
    soustraction absolue ``-0.38`` (P6/P7).

    Financement seul (question PME fiscale) : même famille proportionnelle
    ``score' = score * (1 - financing_alpha)`` à la place de ``-0.28``.

    ``mismatch_alpha`` / ``financing_alpha`` sont des heuristiques
    **provisoires** (défauts 0.25 / 0.35) à calibrer sur le benchmark PME.

    ``penalty`` est conservé pour compatibilité d'appel mais **ignoré** : il
    ne doit plus être réinterprété comme un alpha.
    """
    del penalty  # noqa: F841 — deprecated absolute mismatch subtraction (P7); ignored
    if not chunks or not is_pme_beneficiary_question(question):
        return chunks

    # Clamp alphas into a safe open unit interval (identity at 0, no full wipe).
    mismatch_alpha = min(max(float(mismatch_alpha), 0.0), 0.999)
    financing_alpha = min(max(float(financing_alpha), 0.0), 0.999)

    fiscal_q = is_pme_fiscal_question(question)
    adjusted: List[Dict[str, Any]] = []
    for chunk in chunks:
        c = dict(chunk)
        score_before = float(c.get("rerank_score") or c.get("final_score") or 0.0)
        score = score_before
        text = " ".join(
            str(c.get(k) or "")
            for k in ("chunk_text", "full_article_text", "theme", "title")
        )
        if article_mentions_pme(c):
            score += boost
            c["pme_retrieval_boost"] = "pme_match"
            if fiscal_q:
                if chunk_mentions_pme_fiscal(text):
                    score += 0.22
                    c["pme_retrieval_boost"] = "pme_fiscal_match"
                elif chunk_mentions_pme_financing(text):
                    # Proportional demotion (B/D family); do not stack mismatch_alpha.
                    score = score * (1.0 - financing_alpha)
                    c["pme_retrieval_penalty"] = "pme_financing_only"
                    c["pme_penalty_alpha"] = financing_alpha
                if re.search(r"conditions?.{0,30}b[ée]n[ée]fic|[ée]ligib", text, re.I):
                    score += 0.12
        else:
            score = score * (1.0 - mismatch_alpha)
            c["pme_retrieval_penalty"] = "pme_mismatch"
            c["pme_penalty_alpha"] = mismatch_alpha
        c["pme_score_before"] = round(score_before, 4)
        c["rerank_score"] = round(max(0.0, score), 4)
        c["pme_score_after"] = c["rerank_score"]
        adjusted.append(c)

    adjusted.sort(
        key=lambda x: float(x.get("rerank_score") or x.get("final_score") or 0.0),
        reverse=True,
    )
    return adjusted


def prioritize_pme_articles(articles: List[Dict[str, Any]], *, question: str = "") -> List[Dict[str, Any]]:
    """Garde les articles PME en tête ; priorité fiscale si la question le demande."""
    if not articles:
        return articles
    fiscal_q = is_pme_fiscal_question(question)
    if fiscal_q:
        fiscal_pme = [a for a in articles if article_mentions_pme_fiscal(a)]
        if fiscal_pme:
            others = [a for a in articles if a not in fiscal_pme]
            return fiscal_pme + others
    pme = [a for a in articles if article_mentions_pme(a)]
    if not pme:
        return articles
    others = [a for a in articles if a not in pme]
    return pme + others


def articles_cover_pme_question(articles: List[Dict[str, Any]]) -> bool:
    return any(article_mentions_pme(a) for a in (articles or []))


__all__ = [
    "apply_pme_rerank_adjustment",
    "article_mentions_pme",
    "article_mentions_pme_fiscal",
    "articles_cover_pme_question",
    "chunk_mentions_pme",
    "chunk_mentions_pme_fiscal",
    "chunk_mentions_pme_financing",
    "is_pme_beneficiary_question",
    "is_pme_fiscal_question",
    "is_pme_newly_created_question",
    "pme_embedding_bits",
    "pme_rerank_query",
    "pme_sub_queries",
    "prioritize_pme_articles",
    "scroll_pme_fiscal_chunks",
    "supplement_pme_fiscal_candidates",
]
