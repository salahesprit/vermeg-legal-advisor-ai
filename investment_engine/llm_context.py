"""Sélection finale, fusion d'articles et prompt juridique pour investment_assistant.

N'intervient qu'après le reranking. Ne touche ni au retrieval ni à la cohérence géographique.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# Seuil post-rerank pour le contexte LLM (investment_assistant uniquement)
LLM_RERANK_MIN_SCORE = 0.07
LLM_EXCHANGE_RERANK_MIN_SCORE = 0.28
LLM_MAX_ARTICLES = 10
LLM_MAX_ARTICLES_TRE_GENERAL = 10
# Pad post-seuil pour questions procédurales uniquement (évite le singleton trap)
LLM_RERANK_MIN_KEEP = 5
LLM_MAX_CHARS_PER_ARTICLE = 4500

# Budget contexte Ollama (fenêtre 4096 tokens)
LLM_CONTEXT_WINDOW = 4096
LLM_BUDGET_INSTRUCTIONS = 500
LLM_BUDGET_RESPONSE_RESERVE = 600
LLM_BUDGET_LEGAL_CASE_DEFAULT = 400
LLM_BUDGET_CHUNKS_MIN = 400
LLM_COMPRESS_MAX_CHARS = 900
LLM_HIGH_RELEVANCE_SCORE = 0.32

_ART_LABEL_RE = re.compile(r"^\s*art(?:icle)?\.?\s*(.+)$", re.IGNORECASE)

_EXCHANGE_COLLECTIONS = frozenset({"exchange_code", "exchange_decree", "exchange_circular"})
_COMPANY_COLLECTIONS = frozenset({"company_code"})


def exchange_document_provenance(chunk: Dict[str, Any]) -> Optional[str]:
    """Libellé de provenance pour le contexte LLM (droit des changes)."""
    coll = str(chunk.get("collection") or "").lower()
    doc_type = str(chunk.get("document_type") or "").lower()

    if coll == "exchange_code" or doc_type == "exchange_code":
        return "Code des changes"
    if coll == "exchange_decree" or doc_type == "exchange_decree":
        return "Décret d'application"
    if coll == "exchange_circular" or doc_type == "exchange_circular":
        number = chunk.get("number") or ""
        return f"Circulaire BCT{' n° ' + number if number else ''}"
    if coll in _EXCHANGE_COLLECTIONS or chunk.get("domain") == "changes":
        title = str(chunk.get("title") or "")
        if "circulaire" in title.lower():
            return "Circulaire BCT"
        if "décret" in title.lower() or "decret" in title.lower():
            return "Décret d'application"
        return "Code des changes"
    return None


def company_document_provenance(chunk: Dict[str, Any]) -> Optional[str]:
    """Libellé de provenance pour le Code des sociétés commerciales."""
    coll = str(chunk.get("collection") or "").lower()
    doc_type = str(chunk.get("document_type") or "").lower()
    if coll in _COMPANY_COLLECTIONS or doc_type in ("code_societes", "company_code"):
        return "Code des sociétés commerciales"
    if chunk.get("domain") == "company" or chunk.get("category") == "company_law":
        return "Code des sociétés commerciales"
    return None


def _article_collection(chunk: Dict[str, Any]) -> str:
    return str(chunk.get("collection") or chunk.get("_collection") or "").lower()


def is_finance_law_article(chunk: Dict[str, Any]) -> bool:
    coll = _article_collection(chunk)
    return coll.startswith("lois_finances") or "finances" in coll


def is_exchange_law_article(chunk: Dict[str, Any]) -> bool:
    coll = _article_collection(chunk)
    if coll in _EXCHANGE_COLLECTIONS or chunk.get("domain") == "changes":
        return True
    return exchange_document_provenance(chunk) is not None


def balance_tre_general_articles(
    articles: List[Dict[str, Any]],
    *,
    max_total: int = LLM_MAX_ARTICLES_TRE_GENERAL,
    min_per_domain: int = 3,
) -> List[Dict[str, Any]]:
    """Garantit des articles lois de finances ET code des changes pour TRE général."""
    ranked = sorted(
        articles,
        key=lambda c: float(c.get("rerank_score") or 0.0),
        reverse=True,
    )
    finance = [a for a in ranked if is_finance_law_article(a)]
    exchange = [a for a in ranked if is_exchange_law_article(a)]

    picked: List[Dict[str, Any]] = []
    seen_ids: set = set()

    def _add(items: List[Dict[str, Any]], limit: int) -> None:
        for item in items[:limit]:
            key = item.get("point_id") or id(item)
            if key not in seen_ids:
                seen_ids.add(key)
                picked.append(item)

    _add(finance, min_per_domain)
    _add(exchange, min_per_domain)

    if not any(is_exchange_law_article(a) for a in picked):
        _add([a for a in ranked if is_exchange_law_article(a)], min_per_domain)
    if not any(is_finance_law_article(a) for a in picked):
        _add([a for a in ranked if is_finance_law_article(a)], min_per_domain)

    for item in ranked:
        if len(picked) >= max_total:
            break
        key = item.get("point_id") or id(item)
        if key not in seen_ids:
            seen_ids.add(key)
            picked.append(item)

    return picked[:max_total] if picked else ranked[:max_total]


def _chunk_selection_key(chunk: Dict[str, Any]) -> Any:
    """Identifiant stable pour dédupliquer lors du pad MIN_KEEP."""
    return chunk.get("point_id") if chunk.get("point_id") is not None else id(chunk)


def is_procedure_llm_selection(
    question: str = "",
    intent: Optional[Dict[str, Any]] = None,
) -> bool:
    """True si le contexte de sélection LLM est procédural (pipeline existant)."""
    intent = intent or {}
    if str(intent.get("question_type") or "").lower() == "procedure":
        return True
    if str(intent.get("unified_intent") or "").lower() == "procedure":
        return True
    renderer = str(intent.get("renderer") or "").lower()
    if renderer == "procedure_steps_renderer":
        return True
    if question:
        from investment_engine.response_intent import is_procedure_form_question

        return bool(is_procedure_form_question(question))
    return False


def select_chunks_for_llm(
    chunks: List[Dict[str, Any]],
    *,
    min_score: Optional[float] = None,
    max_articles: Optional[int] = None,
    min_keep: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Après rerank : score >= seuil, plafonné.

    Si ``min_keep`` est défini (questions procédure uniquement) et qu'il existe
    au moins un article éligible mais moins de ``min_keep``, complète avec les
    suivants du classement rerank (sans doublon), puis coupe à ``max_articles``.

    Eligible vide → liste vide (fallback top-MAX inchangé dans ``prepare_articles_for_llm``).
    """
    threshold = LLM_RERANK_MIN_SCORE if min_score is None else min_score
    max_articles = max_articles or LLM_MAX_ARTICLES
    ranked = sorted(
        chunks,
        key=lambda c: float(c.get("rerank_score") or 0.0),
        reverse=True,
    )
    eligible = [
        c for c in ranked
        if float(c.get("rerank_score") or 0.0) >= threshold
    ]
    if not eligible:
        return []

    selected = list(eligible)
    if min_keep is not None and len(selected) < min_keep:
        seen = {_chunk_selection_key(c) for c in selected}
        for chunk in ranked:
            if len(selected) >= min_keep:
                break
            key = _chunk_selection_key(chunk)
            if key in seen:
                continue
            seen.add(key)
            selected.append(chunk)

    return selected[:max_articles]


def _merge_key(chunk: Dict[str, Any]) -> Tuple[Any, ...]:
    """Même document + même article → une seule entrée."""
    coll = chunk.get("collection") or ""
    if coll in _EXCHANGE_COLLECTIONS or chunk.get("domain") == "changes":
        doc = chunk.get("number") or chunk.get("title") or chunk.get("source_file") or "exchange"
        article = chunk.get("article_label") or chunk.get("article") or chunk.get("chunk_id")
        return (str(coll), str(doc), str(article))

    doc = (
        chunk.get("law_number")
        or chunk.get("decret_number")
        or chunk.get("law_title")
        or chunk.get("title")
        or chunk.get("source_file")
        or chunk.get("document")
        or "unknown"
    )
    article = (
        chunk.get("article_key")
        or chunk.get("article_label")
        or chunk.get("article_number")
        or chunk.get("point_id")
    )
    year = chunk.get("fiscal_year")
    return (str(doc), str(article), year)


def _chunk_sort_index(chunk: Dict[str, Any]) -> Tuple[int, int]:
    idx = chunk.get("chunk_index")
    if idx is None:
        idx = 10**9
    score = float(chunk.get("rerank_score") or 0.0)
    return (int(idx), -int(score * 10_000))


def merge_article_chunks(chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fusionne les chunks du même document/article (texte concaténé dans l'ordre)."""
    buckets: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    order: List[Tuple[Any, ...]] = []

    for chunk in chunks:
        key = _merge_key(chunk)
        if key not in buckets:
            order.append(key)
        buckets[key].append(chunk)

    merged: List[Dict[str, Any]] = []
    for key in order:
        group = sorted(buckets[key], key=_chunk_sort_index)
        base = dict(group[0])
        texts: List[str] = []
        seen_text: set = set()
        best_score = float(base.get("rerank_score") or 0.0)

        for part in group:
            best_score = max(best_score, float(part.get("rerank_score") or 0.0))
            text = (part.get("chunk_text") or part.get("full_article_text") or "").strip()
            if not text or text in seen_text:
                continue
            seen_text.add(text)
            texts.append(text)

        combined = "\n\n".join(texts)
        if len(combined) > LLM_MAX_CHARS_PER_ARTICLE:
            combined = (
                combined[:LLM_MAX_CHARS_PER_ARTICLE]
                + "\n[...extrait tronqué — se limiter au texte ci-dessus...]"
            )

        base["chunk_text"] = combined
        base["full_article_text"] = combined
        base["rerank_score"] = round(best_score, 4)
        base["_merged_chunk_count"] = len(group)
        base["_display_label"] = format_chunk_display_label(base)
        merged.append(base)

    # Conservé l'ordre du meilleur score reranker (premier chunk de chaque groupe)
    merged.sort(key=lambda c: float(c.get("rerank_score") or 0.0), reverse=True)
    return merged


def format_chunk_display_label(chunk: Dict[str, Any]) -> str:
    """Label court pour les logs (ex. LF2026 Art62)."""
    label = chunk.get("article_label") or chunk.get("article") or "?"
    short_art = str(label).replace("Art.", "Art").replace(" ", "")
    company = company_document_provenance(chunk)
    if company:
        return f"CSC {short_art}"
    provenance = exchange_document_provenance(chunk)
    if provenance:
        number = chunk.get("number") or ""
        prefix = provenance.replace(" n° " + str(number), "") if number else provenance
        if number and "Circulaire" in provenance:
            return f"BCT {number} {short_art}"
        if "Code" in provenance:
            return f"Code changes {short_art}"
        if "Décret" in provenance:
            return f"Déc. {number or 'appl.'} {short_art}"
    year = chunk.get("fiscal_year")
    decret = chunk.get("decret_number")
    law = chunk.get("law_number")

    if decret:
        return f"Décret {decret} {short_art}"
    if year:
        return f"LF{year} {short_art}"
    if law:
        return f"Loi {law} {short_art}"
    title = chunk.get("title") or chunk.get("law_title") or "Document"
    short_title = str(title)[:40]
    return f"{short_title} {short_art}"


def _section_header(chunk: Dict[str, Any]) -> str:
    company = company_document_provenance(chunk)
    if company:
        art = chunk.get("article") or chunk.get("article_label") or ""
        return f"## {company} — {art}".rstrip(" —")
    provenance = exchange_document_provenance(chunk)
    if provenance:
        title = chunk.get("title") or provenance
        return f"## {provenance} — {title}"
    decret = chunk.get("decret_number")
    if decret:
        return f"## Décret {decret}"
    year = chunk.get("fiscal_year")
    if year is not None:
        return f"## ANNÉE {year}"
    title = chunk.get("law_title") or chunk.get("title") or "Document"
    return f"## {title}"


def _article_header(chunk: Dict[str, Any]) -> str:
    label = str(chunk.get("article_label") or "?")
    match = _ART_LABEL_RE.match(label)
    if match:
        return f"### Article {match.group(1).strip()}"
    return f"### {label}"


def build_legal_documents_context(articles: List[Dict[str, Any]]) -> str:
    """Contexte juridique propre : uniquement les articles réellement envoyés."""
    if not articles:
        return "(aucun article)"

    # Grouper par section tout en préservant l'ordre de pertinence globale
    section_order: List[str] = []
    by_section: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for article in articles:
        header = _section_header(article)
        if header not in by_section:
            section_order.append(header)
        by_section[header].append(article)

    blocks: List[str] = []
    for header in section_order:
        blocks.append(header)
        blocks.append("")
        for article in by_section[header]:
            blocks.append(_article_header(article))
            blocks.append("")
            text = (
                article.get("full_article_text")
                or article.get("chunk_text")
                or ""
            ).strip()
            blocks.append(text)
            blocks.append("")
    return "\n".join(blocks).strip()


def build_investment_legal_prompt(question: str, articles: List[Dict[str, Any]]) -> str:
    """Prompt LLM : ROLE / MISSION / REGLES / DOCUMENTS / QUESTION / Réponse."""
    from rag_context import SYSTEM_PROMPT

    context = build_legal_documents_context(articles)
    return (
        f"{SYSTEM_PROMPT}\n\n"
        f"DOCUMENTS\n\n"
        f"{context}\n\n"
        f"QUESTION\n\n"
        f"{question}\n\n"
        f"Réponse\n"
    )


def print_fused_chunks_for_llm(articles: List[Dict[str, Any]]) -> None:
    """Affiche la liste des articles fusionnés juste avant le prompt."""
    width = 52
    print()
    print("=" * width)
    print("CHUNKS FUSIONNES ENVOYES AU LLM")
    print("=" * width)
    if not articles:
        print("(aucun)")
        return
    for article in articles:
        label = article.get("_display_label") or format_chunk_display_label(article)
        score = article.get("rerank_score", "n/a")
        n = article.get("_merged_chunk_count", 1)
        suffix = f" ({n} chunks fusionnés)" if n and n > 1 else ""
        print(f"[OK] {label}  [score={score}]{suffix}")
    print()


def estimate_tokens(text: str) -> int:
    """Estimation grossière (~4 caractères par token)."""
    return max(1, len(text or "") // 4)


def _normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _chunk_label(chunk: Dict[str, Any]) -> str:
    return (
        chunk.get("_display_label")
        or format_chunk_display_label(chunk)
        or str(chunk.get("article_label") or chunk.get("article") or "?")
    )


def infer_chunk_legal_domain(chunk: Dict[str, Any]) -> str:
    """Déduit le domaine juridique d'un chunk (finance / investment / exchange)."""
    explicit = str(chunk.get("legal_domain") or chunk.get("domain") or "").lower()
    if explicit in ("finance", "investment", "exchange", "changes"):
        return "exchange" if explicit == "changes" else explicit

    coll = _article_collection(chunk)
    if coll in _EXCHANGE_COLLECTIONS or "exchange" in coll:
        return "exchange"
    if "investment" in coll or coll in ("investment_law", "investment_decrets"):
        return "investment"
    if coll.startswith("lois_finances") or "finances" in coll:
        return "finance"
    return "finance"


_INVESTMENT_TOPIC_RE = re.compile(
    r"prime.{0,25}invest|developpement\s+regional|\bzdr\b|"
    r"loi.{0,15}investissement|apii\b|incitation.{0,15}invest",
    re.IGNORECASE,
)
_EQUIPMENT_TOPIC_RE = re.compile(
    r"equipement|materiel|importation.{0,20}bien|tva.{0,20}equipement",
    re.IGNORECASE,
)
_TOURISM_TOPIC_RE = re.compile(
    r"tourisme|hotellerie|projet\s+touristique",
    re.IGNORECASE,
)
_FISCAL_INCOME_RE = re.compile(
    r"revenu|impot|fiscal|salar|retenue|convention\s+fiscale|irpp|tre\b",
    re.IGNORECASE,
)


def detect_chunk_topics(chunk: Dict[str, Any]) -> Set[str]:
    """Signaux thématiques d'un chunk (hors domaine collection)."""
    text = " ".join(
        str(chunk.get(k) or "")
        for k in ("chunk_text", "full_article_text", "title", "theme", "search_text")
    )
    tags = " ".join(str(t) for t in (chunk.get("tags") or []))
    combined = f"{text} {tags} {_article_collection(chunk)}"
    topics: Set[str] = set()
    if _INVESTMENT_TOPIC_RE.search(combined):
        topics.add("investment")
    if _EQUIPMENT_TOPIC_RE.search(combined):
        topics.add("equipment")
    if _TOURISM_TOPIC_RE.search(combined):
        topics.add("tourism")
    if _FISCAL_INCOME_RE.search(combined):
        topics.add("fiscal_income")
    if infer_chunk_legal_domain(chunk) == "investment":
        topics.add("investment_collection")
    return topics


_CADRE_INCOMPATIBLE_DOMAINS: Dict[str, frozenset] = {
    "employment": frozenset({"investment"}),
    "personal_fiscal": frozenset({"investment"}),
    "fiscal": frozenset({"investment"}),
    "student": frozenset({"investment"}),
    "exchange": frozenset({"investment"}),
    "vat": frozenset({"investment"}),
}

_CADRE_REJECT_TOPICS: Dict[str, frozenset] = {
    "employment": frozenset({"investment", "equipment", "tourism", "investment_collection"}),
    "personal_fiscal": frozenset({"investment", "equipment", "tourism", "investment_collection"}),
    "fiscal": frozenset({"investment", "equipment", "tourism", "investment_collection"}),
    "student": frozenset({"investment", "tourism", "investment_collection"}),
    "exchange": frozenset({"investment", "tourism"}),
    "vat": frozenset({"investment", "tourism"}),
}

_CADRE_ALLOWED_DOMAINS: Dict[str, frozenset] = {
    "employment": frozenset({"finance", "exchange"}),
    "personal_fiscal": frozenset({"finance", "exchange"}),
    "fiscal": frozenset({"finance", "exchange"}),
    "student": frozenset({"finance", "exchange"}),
    "exchange": frozenset({"exchange", "finance"}),
    "investment": frozenset({"investment", "finance"}),
    "company": frozenset({"investment", "finance"}),
    "import": frozenset({"exchange", "investment", "finance"}),
    "vat": frozenset({"finance"}),
    "export": frozenset({"investment", "finance"}),
    "tourism": frozenset({"investment", "finance"}),
    "all": frozenset({"finance", "exchange", "investment"}),
    "unknown": frozenset({"finance", "exchange", "investment"}),
}


def _intention_keyword_hits(text: str, intentions: Sequence[str]) -> int:
    norm_text = _normalize_text(text)
    hits = 0
    for phrase in intentions:
        tokens = [t for t in _normalize_text(phrase).split() if len(t) > 3]
        if tokens and all(tok in norm_text for tok in tokens[:2]):
            hits += 1
    return hits


def is_chunk_domain_compatible(
    chunk: Dict[str, Any],
    *,
    cadre_key: str,
    allowed_domains: Sequence[str],
    intentions: Sequence[str],
    min_score: float,
) -> Tuple[bool, str]:
    """Vérifie la compatibilité documentaire avec le cadre guidage."""
    score = float(chunk.get("rerank_score") or 0.0)
    if score < min_score:
        return False, "score insuffisant"

    text = chunk.get("chunk_text") or chunk.get("full_article_text") or ""
    overlap = _intention_keyword_hits(text, intentions)
    chunk_domain = infer_chunk_legal_domain(chunk)

    incompatible_domains = _CADRE_INCOMPATIBLE_DOMAINS.get(cadre_key, frozenset())
    if chunk_domain in incompatible_domains and overlap < 2:
        return False, "domaine incompatible"

    allowed = _CADRE_ALLOWED_DOMAINS.get(cadre_key, frozenset(allowed_domains or ()))
    if allowed and chunk_domain not in allowed:
        if overlap < 1 and score < LLM_HIGH_RELEVANCE_SCORE:
            return False, "domaine incompatible"

    reject_topics = _CADRE_REJECT_TOPICS.get(cadre_key, frozenset())
    topics = detect_chunk_topics(chunk)
    blocked = topics & reject_topics
    if blocked:
        strict = blocked & frozenset({"investment", "equipment", "tourism", "investment_collection"})
        if strict and overlap < 1:
            label = ", ".join(sorted(strict))
            return False, f"domaine incompatible ({label})"
        if overlap < 1 and score < LLM_HIGH_RELEVANCE_SCORE:
            label = ", ".join(sorted(blocked))
            return False, f"domaine incompatible ({label})"

    return True, ""


@dataclass
class RagContextDebug:
    """Journal de la sélection finale du contexte LLM."""

    cadre_key: str = "unknown"
    intentions: List[str] = field(default_factory=list)
    candidates: List[Dict[str, Any]] = field(default_factory=list)
    retained: List[Dict[str, Any]] = field(default_factory=list)
    rejected: List[Dict[str, Any]] = field(default_factory=list)
    budget: Dict[str, int] = field(default_factory=dict)
    chunk_evaluations: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cadre_key": self.cadre_key,
            "intentions": list(self.intentions),
            "candidates_count": len(self.candidates),
            "retained_count": len(self.retained),
            "rejected": list(self.rejected),
            "budget": dict(self.budget),
            "chunk_evaluations": list(self.chunk_evaluations),
        }


def filter_chunks_by_domain_coherence(
    chunks: Sequence[Dict[str, Any]],
    *,
    cadre_key: str,
    allowed_domains: Sequence[str],
    intentions: Sequence[str],
    min_score: float,
    question: str = "",
    guidance_answers: Optional[Dict[str, str]] = None,
    debug: Optional[RagContextDebug] = None,
    mode: str = "strict",
) -> List[Dict[str, Any]]:
    """Filtre post-rerank : strict (profil∧domaine∧intentions) or relaxed (domaine)."""
    from investment_engine.legal_chunk_compat import (
        filter_chunks_relaxed,
        filter_chunks_strict,
        should_apply_strict_cadre_filter,
    )

    if not should_apply_strict_cadre_filter(cadre_key):
        retained: List[Dict[str, Any]] = []
        for chunk in chunks:
            score = float(chunk.get("rerank_score") or 0.0)
            if score >= min_score:
                retained.append(chunk)
            elif debug is not None:
                debug.rejected.append({
                    "label": _chunk_label(chunk),
                    "score": chunk.get("rerank_score"),
                    "reason": "score insuffisant",
                    "decision": "DROP",
                })
        return retained

    if mode == "relaxed":
        retained, evaluations = filter_chunks_relaxed(
            chunks,
            cadre_key=cadre_key,
            question=question,
            guidance_answers=guidance_answers,
            min_score=min_score,
            allowed_domains=allowed_domains,
        )
    else:
        retained, evaluations = filter_chunks_strict(
            chunks,
            cadre_key=cadre_key,
            intentions=intentions,
            question=question,
            guidance_answers=guidance_answers,
            min_score=min_score,
            allowed_domains=allowed_domains,
        )


    if debug is not None:
        debug.chunk_evaluations = evaluations
        for ev in evaluations:
            if ev.get("decision") == "DROP":
                debug.rejected.append(ev)
    return retained


def _top_rerank_fallback(
    chunks: Sequence[Dict[str, Any]],
    *,
    limit: int = LLM_MAX_ARTICLES,
) -> List[Dict[str, Any]]:
    """Last-resort LLM packing: highest rerank_score chunks (CE order preserved by score)."""
    ranked = sorted(
        chunks,
        key=lambda c: float(c.get("rerank_score") or 0.0),
        reverse=True,
    )
    return list(ranked[: max(1, limit)])


_ESSENTIAL_LINE_RE = re.compile(
    r"\bart(?:icle)?\.?\s*\d|"
    r"\bexon[ée]ration\b|\babattement\b|\bavantage\b|\bprime\b|"
    r"\bcondition\b|\bsous\s+réserve\b|\bà\s+condition\b|"
    r"\bobligation\b|\bdoit\b|\best\s+tenu\b|"
    r"\brevenu\b|\bimpos\b|\bretenue\b|\bconvention\b",
    re.IGNORECASE,
)


def compress_chunk_text(
    text: str,
    *,
    intentions: Sequence[str] = (),
    max_chars: int = LLM_COMPRESS_MAX_CHARS,
) -> str:
    """Raccourcit un chunk : article, disposition, condition, avantage, obligation."""
    raw = (text or "").strip()
    if not raw or len(raw) <= max_chars:
        return raw

    sentences = re.split(r"(?<=[.;!?])\s+", raw)
    scored: List[Tuple[int, str]] = []
    norm_intents = [_normalize_text(p) for p in intentions if p]

    for sent in sentences:
        sent = sent.strip()
        if len(sent) < 12:
            continue
        score = 0
        if _ESSENTIAL_LINE_RE.search(sent):
            score += 3
        norm_sent = _normalize_text(sent)
        for phrase in norm_intents:
            tokens = [t for t in phrase.split() if len(t) > 3]
            if tokens and sum(1 for t in tokens[:3] if t in norm_sent) >= 2:
                score += 2
                break
        if score > 0:
            scored.append((score, sent))

    if not scored:
        return raw[:max_chars] + "\n[...extrait tronqué...]"

    scored.sort(key=lambda x: (-x[0], sentences.index(x[1]) if x[1] in sentences else 0))
    parts: List[str] = []
    total = 0
    seen: set = set()
    for _, sent in scored:
        if sent in seen:
            continue
        seen.add(sent)
        if total + len(sent) + 2 > max_chars:
            break
        parts.append(sent)
        total += len(sent) + 2

    if not parts:
        return raw[:max_chars] + "\n[...extrait tronqué...]"
    return "\n".join(parts)


def compress_articles_for_llm(
    articles: Sequence[Dict[str, Any]],
    *,
    intentions: Sequence[str] = (),
    max_chars: int = LLM_COMPRESS_MAX_CHARS,
) -> List[Dict[str, Any]]:
    """Applique la compression sur chaque article fusionné."""
    out: List[Dict[str, Any]] = []
    for article in articles:
        copy = dict(article)
        text = copy.get("chunk_text") or copy.get("full_article_text") or ""
        compressed = compress_chunk_text(text, intentions=intentions, max_chars=max_chars)
        copy["chunk_text"] = compressed
        copy["full_article_text"] = compressed
        copy["_compressed"] = len(compressed) < len(text)
        out.append(copy)
    return out


def compute_chunks_token_budget(
    *,
    question: str = "",
    legal_case_text: str = "",
    instructions_tokens: int = LLM_BUDGET_INSTRUCTIONS,
    response_reserve: int = LLM_BUDGET_RESPONSE_RESERVE,
    legal_case_tokens: Optional[int] = None,
) -> Dict[str, int]:
    """Calcule le budget tokens restant pour les chunks documentaires."""
    q_tokens = estimate_tokens(question)
    lc_tokens = legal_case_tokens if legal_case_tokens is not None else (
        estimate_tokens(legal_case_text) if legal_case_text else LLM_BUDGET_LEGAL_CASE_DEFAULT
    )
    used = instructions_tokens + q_tokens + lc_tokens + response_reserve
    chunks_budget = max(LLM_BUDGET_CHUNKS_MIN, LLM_CONTEXT_WINDOW - used)
    return {
        "instructions": instructions_tokens,
        "question": q_tokens,
        "legal_case": lc_tokens,
        "response_reserve": response_reserve,
        "chunks": chunks_budget,
        "total": instructions_tokens + q_tokens + lc_tokens + chunks_budget,
        "window": LLM_CONTEXT_WINDOW,
    }


def apply_chunks_token_budget(
    articles: Sequence[Dict[str, Any]],
    *,
    budget_tokens: int,
    debug: Optional[RagContextDebug] = None,
) -> List[Dict[str, Any]]:
    """Ajoute des articles jusqu'au plafond de tokens (ordre rerank)."""
    retained: List[Dict[str, Any]] = []
    used = 0
    seen_keys: set = set()

    for article in articles:
        key = _merge_key(article)
        if key in seen_keys:
            if debug is not None:
                debug.rejected.append({
                    "label": _chunk_label(article),
                    "score": article.get("rerank_score"),
                    "reason": "doublon",
                })
            continue
        text = article.get("chunk_text") or article.get("full_article_text") or ""
        header = f"{_section_header(article)}\n{_article_header(article)}\n"
        tokens = estimate_tokens(header + text)
        if used + tokens > budget_tokens:
            if debug is not None:
                debug.rejected.append({
                    "label": _chunk_label(article),
                    "score": article.get("rerank_score"),
                    "reason": "dépassement budget",
                    "tokens": tokens,
                })
            continue
        seen_keys.add(key)
        used += tokens
        retained.append(article)

    if debug is not None:
        debug.budget["chunks_used"] = used
    return retained


def prepare_articles_for_llm(
    payloads: List[Dict[str, Any]],
    *,
    question: str = "",
    intent: Optional[Dict[str, Any]] = None,
    retrieval_plan: Any = None,
    guidance_answers: Optional[Dict[str, str]] = None,
    legal_case_text: str = "",
    verbose: bool = False,
) -> List[Dict[str, Any]]:
    """Pipeline post-rerank : sélection → fusion → cohérence → compression → budget."""
    from investment_engine.retrieval_strategy import rag_debug_enabled

    plan_debug = (intent or {}).get("_retrieval_strategy") or {}
    cadre_key = (
        getattr(retrieval_plan, "cadre_key", None)
        or plan_debug.get("cadre_key")
        or "unknown"
    )
    domains = list(
        getattr(retrieval_plan, "domains", None)
        or plan_debug.get("domains")
        or ["finance"]
    )
    intentions = list(
        getattr(retrieval_plan, "intention_phrases", None)
        or plan_debug.get("intentions")
        or []
    )
    original_question = (
        getattr(retrieval_plan, "original_question", None)
        or plan_debug.get("original_question")
        or question
    )
    suppress_tre_dual_default = bool(
        getattr(retrieval_plan, "suppress_tre_dual_default", False)
        or plan_debug.get("suppress_tre_dual_default")
    )

    min_score = LLM_RERANK_MIN_SCORE
    if intent and intent.get("is_exchange"):
        min_score = LLM_EXCHANGE_RERANK_MIN_SCORE
        dbg = intent.get("_debug") or {}
        if dbg.get("multi_query"):
            min_score = LLM_RERANK_MIN_SCORE

    debug: Optional[RagContextDebug] = None
    if rag_debug_enabled(verbose):
        debug = RagContextDebug(
            cadre_key=cadre_key,
            intentions=intentions,
        )

    procedure_min_keep: Optional[int] = None
    if is_procedure_llm_selection(question, intent):
        procedure_min_keep = LLM_RERANK_MIN_KEEP

    selected = select_chunks_for_llm(
        payloads, min_score=min_score, min_keep=procedure_min_keep
    )
    if intent and intent.get("is_tre_general"):
        selected = balance_tre_general_articles(
            select_chunks_for_llm(payloads, min_score=LLM_RERANK_MIN_SCORE, max_articles=30)
            or payloads,
        )
    if not selected and payloads:
        selected = select_chunks_for_llm(
            payloads, min_score=LLM_RERANK_MIN_SCORE, min_keep=procedure_min_keep
        )
    if not selected and payloads:
        ranked = sorted(
            payloads,
            key=lambda c: float(c.get("rerank_score") or 0.0),
            reverse=True,
        )
        selected = ranked[:LLM_MAX_ARTICLES]

    if debug is not None:
        debug.candidates = [
            {"label": _chunk_label(c), "score": c.get("rerank_score")}
            for c in selected
        ]

    # Filtre de cohérence documentaire strict (post-rerank, pré-fusion).
    # If strict empties the set: relaxed filter, then top-rerank fallback.
    # Never leave an empty context when CE/pre-filter candidates existed.
    from investment_engine.legal_chunk_compat import should_apply_strict_cadre_filter

    pre_filter_selected = list(selected)
    pre_filter_count = len(pre_filter_selected)
    cadre_filter_meta: Dict[str, Any] = {
        "cadre_key": cadre_key,
        "candidates_before_filter": pre_filter_count,
        "stage": "none",
    }
    if should_apply_strict_cadre_filter(cadre_key) or suppress_tre_dual_default:
        selected = filter_chunks_by_domain_coherence(
            pre_filter_selected,
            cadre_key=cadre_key,
            allowed_domains=domains,
            intentions=intentions,
            min_score=min_score,
            question=question or original_question,
            guidance_answers=guidance_answers,
            debug=debug,
            mode="strict",
        )
        cadre_filter_meta["stage"] = "strict"
        cadre_filter_meta["retained_strict"] = len(selected)

        if pre_filter_count > 0 and not selected:
            selected = filter_chunks_by_domain_coherence(
                pre_filter_selected,
                cadre_key=cadre_key,
                allowed_domains=domains,
                intentions=intentions,
                min_score=min_score,
                question=question or original_question,
                guidance_answers=guidance_answers,
                debug=debug,
                mode="relaxed",
            )
            cadre_filter_meta["stage"] = "relaxed"
            cadre_filter_meta["retained_relaxed"] = len(selected)

        if pre_filter_count > 0 and not selected:
            selected = _top_rerank_fallback(
                pre_filter_selected, limit=LLM_MAX_ARTICLES
            )
            cadre_filter_meta["stage"] = "top_rerank_fallback"
            cadre_filter_meta["retained_fallback"] = len(selected)

        if intent is not None and cadre_filter_meta["stage"] != "strict":
            intent["_rag_cadre_filter_fallback"] = dict(cadre_filter_meta)
        if (
            should_apply_strict_cadre_filter(cadre_key)
            and pre_filter_count > 0
            and cadre_filter_meta["stage"] != "strict"
            and intent is not None
        ):
            intent["_rag_cadre_no_match"] = {
                "cadre_key": cadre_key,
                "candidates_before_filter": pre_filter_count,
                "recovered_via": cadre_filter_meta["stage"],
                "retained": len(selected),
            }

    # Absolute safety: CE/payloads existed but packing still empty
    if not selected and payloads:
        selected = _top_rerank_fallback(payloads, limit=LLM_MAX_ARTICLES)
        if intent is not None:
            intent["_rag_cadre_filter_fallback"] = {
                "cadre_key": cadre_key,
                "stage": "payloads_top_rerank_fallback",
                "retained_fallback": len(selected),
            }

    merged = merge_article_chunks(selected)

    if intent and intent.get("is_exchange") and not intent.get("is_tre_general"):
        from knowledge.exchange_topics import filter_merged_articles_by_topic

        merged = filter_merged_articles_by_topic(merged, intent)

    # Compression puis budget dynamique de tokens
    merged = compress_articles_for_llm(merged, intentions=intentions)

    budget = compute_chunks_token_budget(
        question=question or original_question,
        legal_case_text=legal_case_text,
    )
    if debug is not None:
        debug.budget = dict(budget)

    merged = apply_chunks_token_budget(
        merged,
        budget_tokens=budget["chunks"],
        debug=debug,
    )

    if debug is not None:
        debug.retained = [
            {"label": _chunk_label(a), "score": a.get("rerank_score")}
            for a in merged
        ]
        if intent is not None:
            intent["_rag_context_debug"] = debug.to_dict()

    return merged
