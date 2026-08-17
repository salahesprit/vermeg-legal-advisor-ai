#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rag_context.py
==============
Couche POST-RETRIEVAL : filtrage, selection finale, structuration du
contexte et prompts adaptes au type de question (optimise Ministral 8B).

Principe : le SLM ne selectionne ni n'organise les sources — tout est
fait en amont par du code deterministe.
"""

import re
from collections import defaultdict
from typing import Dict, List, Optional, Set

from tag_utils import TAG_EXPANSIONS, _strip_accents, _WORD_RE, _STOPWORDS_FR
from investment_engine.legal_system_prompt import (
    RAG_COMPARISON_SUPPLEMENT,
    RAG_RESPONSE_REMINDER,
    RAG_SYSTEM_PROMPT,
)

# ---------------------------------------------------------------------------
# Types de question
# ---------------------------------------------------------------------------
QUESTION_TYPE_COMPARISON = "comparison"
QUESTION_TYPE_ADVANTAGES = "advantages"
QUESTION_TYPE_CONDITIONS = "conditions"
QUESTION_TYPE_RESTRICTIONS = "restrictions"
QUESTION_TYPE_DEFINITION = "definition"
QUESTION_TYPE_ARTICLE_LOOKUP = "article_lookup"
QUESTION_TYPE_PROCEDURE = "procedure"
QUESTION_TYPE_FACTUAL = "factual"

_COMPARISON_RE = re.compile(
    r"diff[ée]rence|compar|entre.+et|changement|[ée]volution|qu['']est.ce qui a chang[ée]|modifi[ée]?s?\b",
    re.IGNORECASE,
)
_ADVANTAGES_RE = re.compile(
    r"\bavantages?\b|\bb[ée]n[ée]fice\s+d['’]un\s+avantage\b|\bb[ée]n[ée]fices?\s+fiscaux\b|"
    r"\bprivil[èe]ges?\b|\bfranchises?\b|\bexon[ée]rations?\b|\bincitations?\b|\bprimes?\b|\baides?\s+financi",
    re.IGNORECASE,
)
_ENUMERATE_INCENTIVES_RE = re.compile(
    r"\b(?:"
    r"quels?\s+types?|quelles?\s+cat[ée]gories?|"
    r"quels?\s+(?:avantages?|dispositifs?|incitations?|primes?|aides?)"
    r")\b",
    re.IGNORECASE,
)
_CONDITIONS_RE = re.compile(
    r"\bconditions?\b|\b[ée]ligib|\bqui peut\b|\bquels? sont les crit[èe]res\b|\bsous quelles conditions\b",
    re.IGNORECASE,
)
_DEFINITION_RE = re.compile(
    r"\bqu['’]est[- ]?ce\s+qu['’]?(?:un|une|des|le|la|les|l)\b|"
    r"\bqu['’]est[- ]?ce\s+que\b|"
    r"\bce\s+qu['’]est\b|"
    r"\bc['’]est\s+quoi\b|"
    r"\bque\s+signifie\b|"
    r"\bque\s+veut\s+dire\b|"
    r"\bd[ée]finition\b|"
    r"\bd[ée]finis(?:sez)?\b|"
    r"\bdonn(?:e|ez)(?:[- ]moi)?\s+(?:la\s+)?d[ée]finition\b|"
    r"\bexpliqu(?:e|er|ez)(?:[- ]moi)?\b|"
    r"\bm['’]expliqu(?:e|er)\b|"
    r"\bpr[ée]cis(?:e|er|ez)?\b",
    re.IGNORECASE,
)
_ARTICLE_REF_RE = re.compile(
    r"\b(?:l[''])?art(?:icle)?\.?\s*(?:premier|\d+(?:\s*bis|\s*ter|\s*quater)?)\b",
    re.IGNORECASE,
)

# Mots-cles thematiques par tag (pour filtrer les articles hors-sujet
# qui portent le tag uniquement par une mention en passant).
TAG_THEME_KEYWORDS: Dict[str, List[str]] = {
    # Tags unifiés (Phase 3)
    "vat": ["tva", "valeur ajoutee", "taxe sur la valeur"],
    "tre": ["resident", "etranger", "tunisien", "non-resident", "non resident", "tre", "diaspora"],
    "vehicle": ["vehicule", "voiture", "automobile", "motocycle", "camion"],
    "pme": ["pme", "petites et moyennes"],
    "startup": ["startup", "jeune entreprise"],
    "agriculture": ["agricol", "peche", "elevage", "agriculteur"],
    "income_tax": ["impot sur le revenu", "irpp", "revenu des personnes"],
    "corporate_tax": ["impot sur les societes", " societes "],
    "customs": ["douane", "importation", "droits de douane"],
    "retiree": ["retraite", "pension"],
    "exoneration": ["exoneration", "abattement", "avantage fiscal"],
    "tax_incentive": ["avantages fiscaux", "incitations fiscales"],
    "foreign_investor": ["investisseur etranger", "capitaux etrangers"],
    "exchange": ["change", "devise", "transfert"],
    "photovoltaic": ["photovoltaique", "solaire", "panneau"],
    "employee": ["salarie", "employe", "travailleur"],
    # Alias legacy (index non réindexés)
    "tunisiens_residents_etranger": ["resident", "etranger", "tunisien", "non-resident", "non resident"],
    "vehicules_automobiles": ["vehicule", "voiture", "automobile", "motocycle", "camion"],
    "pme_startups": ["pme", "petites et moyennes", "startup"],
    "agriculture_peche": ["agricol", "peche", "elevage"],
    "impot_revenu": ["impot sur le revenu", "irpp", "revenu des personnes"],
    "impot_societes": ["impot sur les societes", " societes "],
    "douane_importation": ["douane", "importation", "droits de douane"],
    "retraite_pension": ["retraite", "pension"],
    "exoneration_avantage_fiscal": ["exoneration", "abattement", "avantage fiscal"],
}

# Limites de contexte par type (SLM = fenetre courte)
TYPE_LIMITS: Dict[str, Dict] = {
    QUESTION_TYPE_COMPARISON: {"max_articles": 10, "per_year": 10, "max_chars": 1400},
    QUESTION_TYPE_ADVANTAGES: {"max_articles": 10, "per_year": 10, "max_chars": 1600},
    QUESTION_TYPE_CONDITIONS: {"max_articles": 10, "per_year": 10, "max_chars": 1600},
    QUESTION_TYPE_RESTRICTIONS: {"max_articles": 10, "per_year": 10, "max_chars": 1600},
    QUESTION_TYPE_DEFINITION: {"max_articles": 10, "per_year": 10, "max_chars": 1800},
    QUESTION_TYPE_ARTICLE_LOOKUP: {"max_articles": 10, "per_year": 10, "max_chars": 2200},
    QUESTION_TYPE_PROCEDURE: {"max_articles": 10, "per_year": 10, "max_chars": 1800},
    QUESTION_TYPE_FACTUAL: {"max_articles": 10, "per_year": 10, "max_chars": 1600},
}

# Un article est ecarte si son score < meilleur_score * ratio
RELATIVE_SCORE_RATIO = 0.72
HIGH_CONFIDENCE_SCORE = 0.85


def is_enumerate_incentives_question(question: str) -> bool:
    """Questions « quels types / catégories / dispositifs » — lister des incitations."""
    return bool(_ENUMERATE_INCENTIVES_RE.search(question or ""))


def detect_question_type(question: str, intent: Dict) -> str:
    if intent.get("is_comparison"):
        return QUESTION_TYPE_COMPARISON
    if _ARTICLE_REF_RE.search(question):
        return QUESTION_TYPE_ARTICLE_LOOKUP
    from knowledge.incentive_loss_retrieval import is_incentive_loss_question
    from investment_engine.response_intent import is_procedure_form_question

    # « retrait des avantages » n'est pas une question sur les avantages
    if is_incentive_loss_question(question):
        return QUESTION_TYPE_RESTRICTIONS
    # FORME procédurale prioritaire sur le sujet (avantages, fiscalité, etc.)
    if is_procedure_form_question(question):
        return QUESTION_TYPE_PROCEDURE
    # FORME définition prioritaire sur le mot-clé sujet (ex. « qu'est-ce qu'un avantage »)
    if _DEFINITION_RE.search(question):
        return QUESTION_TYPE_DEFINITION
    if is_enumerate_incentives_question(question) or _ADVANTAGES_RE.search(question):
        return QUESTION_TYPE_ADVANTAGES
    if _CONDITIONS_RE.search(question):
        return QUESTION_TYPE_CONDITIONS
    return QUESTION_TYPE_FACTUAL


def _normalized(text: str) -> str:
    return _strip_accents((text or "").lower())


def _question_keywords(question: str) -> Set[str]:
    return {
        _strip_accents(t.lower())
        for t in _WORD_RE.findall(question)
        if len(t) >= 4 and t.lower() not in _STOPWORDS_FR
    }


def _tag_keywords(intent: Dict) -> List[str]:
    keywords: List[str] = []
    for tag in intent.get("tags") or []:
        keywords.extend(TAG_THEME_KEYWORDS.get(tag, []))
        expansion = TAG_EXPANSIONS.get(tag, "")
        if expansion:
            keywords.extend(
                _strip_accents(w.lower())
                for w in _WORD_RE.findall(expansion)
                if len(w) >= 4
            )
    # dedupe preserving order
    seen = set()
    unique = []
    for kw in keywords:
        if kw not in seen:
            seen.add(kw)
            unique.append(kw)
    return unique


def theme_matches(article: Dict, keywords: List[str], strict_theme: bool = False) -> bool:
    if not keywords:
        return True
    theme = _normalized(article.get("theme") or "")
    chunk_head = _normalized((article.get("chunk_text") or "")[:600])
    haystack = theme if strict_theme else f"{theme} {chunk_head}"
    return any(kw in haystack for kw in keywords)


def passes_relevance_gate(article: Dict, question: str, intent: Dict) -> bool:
    """Ecarte les articles tagues mais thematiquement hors-sujet."""
    qtype = intent.get("question_type", QUESTION_TYPE_FACTUAL)
    score = article.get("rerank_score", 0)

    if score >= HIGH_CONFIDENCE_SCORE:
        return True

    tag_kws = _tag_keywords(intent)
    if tag_kws:
        # Avantages : le THEME de l'article doit correspondre (evite melange).
        # Comparaison : theme OU debut du chunk (la TVA est souvent dans le corps).
        strict = qtype == QUESTION_TYPE_ADVANTAGES
        if not theme_matches(article, tag_kws, strict_theme=strict):
            return False

    # Pour les questions d'avantages sans tag : le theme doit evoquer la question
    if qtype == QUESTION_TYPE_ADVANTAGES and not intent.get("tags"):
        q_kws = _question_keywords(question)
        theme = _normalized(article.get("theme") or "")
        if q_kws and not any(kw in theme for kw in q_kws):
            return False

    return True


def filter_articles_by_relevance(
    articles: List[Dict], question: str, intent: Dict
) -> List[Dict]:
    if not articles:
        return []

    top_score = max(a.get("rerank_score", 0) for a in articles)
    min_relative = top_score * RELATIVE_SCORE_RATIO

    filtered = []
    for article in articles:
        score = article.get("rerank_score", 0)
        if top_score > 0 and score < min_relative:
            continue
        if not passes_relevance_gate(article, question, intent):
            continue
        filtered.append(article)
    return filtered


def apply_type_limits(articles: List[Dict], intent: Dict) -> List[Dict]:
    qtype = intent.get("question_type", QUESTION_TYPE_FACTUAL)
    limits = TYPE_LIMITS.get(qtype, TYPE_LIMITS[QUESTION_TYPE_FACTUAL])
    max_articles = limits["max_articles"]
    per_year = limits["per_year"]

    if not intent.get("is_comparison"):
        return articles[:max_articles]

    years = intent.get("years") or sorted({a["fiscal_year"] for a in articles if a.get("fiscal_year")})
    by_year: Dict[int, List[Dict]] = defaultdict(list)
    for article in articles:
        year = article.get("fiscal_year")
        if year is not None:
            by_year[year].append(article)

    selected: List[Dict] = []
    seen = set()
    for year in years:
        for article in by_year.get(year, [])[:per_year]:
            key = article.get("article_key") or (article.get("fiscal_year"), article.get("article_label"))
            if key in seen:
                continue
            seen.add(key)
            selected.append(article)

    for article in articles:
        if len(selected) >= max_articles:
            break
        key = article.get("article_key") or (article.get("fiscal_year"), article.get("article_label"))
        if key in seen:
            continue
        seen.add(key)
        selected.append(article)

    return selected[:max_articles]


def extract_focused_text(article: Dict, intent: Dict, max_chars: int) -> str:
    """Extrait le passage le plus pertinent pour le SLM (pas l'article entier)."""
    keywords = _tag_keywords(intent)
    if not keywords:
        keywords = list(_question_keywords(intent.get("_question", "")))

    chunk = article.get("chunk_text") or ""
    full = article.get("full_article_text") or chunk

    # Le chunk d'embedding est souvent plus mono-thematique que l'article complet
    source = chunk if len(chunk) >= 80 else full
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", source) if p.strip()]

    if keywords and paragraphs:
        relevant = [p for p in paragraphs if any(kw in _normalized(p) for kw in keywords)]
        if relevant:
            source = "\n\n".join(relevant)

    if len(source) <= max_chars:
        return source
    return (
        source[:max_chars]
        + "\n[...tronque — ne pas extrapoler au-dela de ce texte...]"
    )


def build_structured_context(articles: List[Dict], question: str, intent: Dict) -> str:
    """Contexte structure par annee puis par article."""
    intent = dict(intent)
    intent["_question"] = question
    qtype = intent.get("question_type", QUESTION_TYPE_FACTUAL)
    max_chars = TYPE_LIMITS.get(qtype, TYPE_LIMITS[QUESTION_TYPE_FACTUAL])["max_chars"]

    is_comparison_pipeline = bool(intent.get("comparison_retrieval"))
    is_comparison = is_comparison_pipeline or (
        qtype == QUESTION_TYPE_COMPARISON and len(intent.get("years") or []) >= 2
    )

    if is_comparison:
        years = intent.get("years") or sorted(
            {a.get("fiscal_year") for a in articles if a.get("fiscal_year")}
        )
        per_year = intent.get("per_year_chunks")
        if per_year:
            by_year = {year: list(chunks) for year, chunks in per_year.items()}
        else:
            by_year: Dict[int, List[Dict]] = defaultdict(list)
            for article in articles:
                year = article.get("fiscal_year")
                if year is not None:
                    by_year[year].append(article)

        blocks: List[str] = []
        for year in years:
            blocks.append(f"ANNEE {year}")
            year_articles = by_year.get(year, [])
            if not year_articles:
                blocks.append("(aucun article recupere pour cette annee)")
            for article in year_articles:
                label = article.get("article_label", "?")
                theme = article.get("theme", "")
                text = extract_focused_text(article, intent, max_chars)
                blocks.append(
                    f"Article {label} | Theme: {theme}\n{text}"
                )
            blocks.append("")
        return "\n".join(blocks).strip()

    by_year: Dict[int, List[Dict]] = defaultdict(list)
    for article in articles:
        year = article.get("fiscal_year")
        if year is not None:
            by_year[year].append(article)

    blocks: List[str] = []
    for year in sorted(by_year.keys()):
        blocks.append(f"## ANNEE FISCALE {year}")
        for article in by_year[year]:
            label = article.get("article_label", "?")
            score = article.get("rerank_score", "n/a")
            status = article.get("status", "standard")
            theme = article.get("theme", "")
            text = extract_focused_text(article, intent, max_chars)

            blocks.append(
                f"### {label} | Loi n {article.get('law_number', '?')} | statut: {status} | score: {score}\n"
                f"Theme: {theme}\n"
                f"CONTENU:\n{text}"
            )
        blocks.append("")

    exchange_articles = [
        a for a in articles
        if a.get("fiscal_year") is None
        and (
            str(a.get("collection") or "") in ("exchange_code", "exchange_decree", "exchange_circular")
            or a.get("domain") == "changes"
        )
    ]
    if exchange_articles:
        try:
            from investment_engine.llm_context import exchange_document_provenance
        except ImportError:
            exchange_document_provenance = None  # type: ignore

        blocks.append("## DROIT DES CHANGES")
        for article in exchange_articles:
            label = article.get("article_label") or article.get("article") or "?"
            prov = (
                exchange_document_provenance(article)
                if exchange_document_provenance
                else "Texte des changes"
            )
            title = article.get("title") or prov
            number = article.get("number") or ""
            text = extract_focused_text(article, intent, max_chars)
            blocks.append(
                f"### {label} | {prov} | {title}"
                + (f" n° {number}" if number else "")
                + f"\nCONTENU:\n{text}"
            )
        blocks.append("")

    return "\n".join(blocks).strip()


def build_comparison_instructions(intent: Dict) -> str:
    tags = intent.get("tags") or []
    years = intent.get("years") or []
    year_txt = " et ".join(str(y) for y in years) if years else "les annees demandees"
    theme = tags[0] if tags else "le sujet demande"

    return (
        f"INSTRUCTION COMPARAISON :\n"
        f"- Compare UNIQUEMENT les dispositions relatives a « {theme} » entre {year_txt}.\n"
        f"- Pour chaque annee, resume ce qui est prevu (taux, dates, beneficiaires).\n"
        f"- Puis liste les DIFFERENCES explicites (ajouts, suppressions, reports de date, nouveaux taux).\n"
        f"- Si un point n'apparait que dans une seule annee, dis-le.\n"
        f"- N'invente PAS de difference : si les textes traitent de sujets differents, dis-le clairement.\n"
        f"- Si les extraits de deux annees concernent des dispositions differentes du meme impot "
        f"(ex: TVA immobilier vs TVA cinema), reponds exactement :\n"
        f"  « Les deux lois parlent de dispositions differentes de {theme.upper() if theme else 'TVA'} ; "
        f"aucune comparaison directe n'est possible. »\n"
        f"- NE PAS comparer des articles qui ne traitent pas du meme sous-sujet."
    )


# ---------------------------------------------------------------------------
# Prompt systeme — juriste tunisien, RAG strict (generation LLM uniquement)
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = RAG_SYSTEM_PROMPT

COMPARISON_SYSTEM_SUPPLEMENT = RAG_COMPARISON_SUPPLEMENT

RESPONSE_REMINDER = RAG_RESPONSE_REMINDER

# Retro-compatibilite : tous les types utilisent le meme prompt systeme
SYSTEM_PROMPTS: Dict[str, str] = {
    QUESTION_TYPE_COMPARISON: SYSTEM_PROMPT,
    QUESTION_TYPE_ADVANTAGES: SYSTEM_PROMPT,
    QUESTION_TYPE_CONDITIONS: SYSTEM_PROMPT,
    QUESTION_TYPE_DEFINITION: SYSTEM_PROMPT,
    QUESTION_TYPE_ARTICLE_LOOKUP: SYSTEM_PROMPT,
    QUESTION_TYPE_FACTUAL: SYSTEM_PROMPT,
}


def build_adaptive_prompt(
    question: str,
    articles: List[Dict],
    intent: Dict,
    comparison_view: str = "",
) -> str:
    qtype = intent.get("question_type", QUESTION_TYPE_FACTUAL)
    system = SYSTEM_PROMPTS.get(qtype, SYSTEM_PROMPT)

    if qtype == QUESTION_TYPE_COMPARISON:
        years = intent.get("years") or []
        tags = intent.get("tags") or []
        theme = tags[0].upper() if tags else "le sujet demande"
        year_a = str(years[0]) if len(years) >= 1 else "XXXX"
        year_b = str(years[1]) if len(years) >= 2 else "YYYY"
        system += COMPARISON_SYSTEM_SUPPLEMENT.format(
            year_a=year_a, year_b=year_b, theme=theme,
        )

    context = build_structured_context(articles, question, intent)

    extra = ""
    if qtype == QUESTION_TYPE_COMPARISON and comparison_view:
        extra = f"=== VUE COMPARAISON PRE-FORMATEE ===\n{comparison_view}\n\n"

    return (
        f"{system}\n\n"
        f"=== DOCUMENTS (par annee et par article) ===\n"
        f"{context}\n\n"
        f"{extra}"
        f"=== QUESTION ===\n"
        f"{question}\n\n"
        f"{RESPONSE_REMINDER}\n\n"
        f"=== REPONSE ===\n"
    )
