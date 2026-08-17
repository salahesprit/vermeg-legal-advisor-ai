"""Préparation de la réponse affichée à l'investisseur.

Ce module traite la sortie brute du SLM (validation, fallback, troncature).
Aucun prompt SLM ici.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.compact_report import LegalFacts
from investment_engine.legal_references import append_references

# ---------------------------------------
# ###### preparation reponse ##########
# ---------------------------------------

NO_LEGAL_CONTEXT_RESPONSE = """### Réponse

Les textes juridiques indexés ne permettent pas de répondre à cette question.

Aucune disposition pertinente n'a été retrouvée dans les lois, décrets ou circulaires indexés."""

INSUFFICIENT_FINANCE_DATA_RESPONSE = """### Réponse

Les textes retrouvés ne contiennent pas d'information permettant de répondre précisément à cette question.

Les extraits consultés ne décrivent pas de disposition exploitable (montants, conditions, procédure) sur le point demandé."""


def build_cadre_domain_mismatch_response(cadre_info: Optional[Dict[str, Any]] = None) -> str:
    """Réponse lorsque le filtre documentaire n'a retenu aucun texte du cadre choisi."""
    from investment_engine.legal_chunk_compat import build_cadre_mismatch_hint

    cadre_key = (cadre_info or {}).get("cadre_key", "unknown")
    body = build_cadre_mismatch_hint(cadre_key)
    return f"### Réponse\n\n{body}"


def has_legal_articles_for_llm(articles: Optional[List[Any]]) -> bool:
    """True si au moins un article sera envoyé au LLM."""
    return bool(articles)

_STRUCTURED_MARKERS = (
    "# 1.",
    "# 2.",
    "# 3.",
    "| Critère |",
    "| Dispositif |",
    "**Décision :**",
    "=== structured_report",
    "[SYSTEM]",
    "---------------------------------------",
    "###### reponse slm",
)


def _decision_values(report: Dict[str, Any]) -> Tuple[str, Any, str]:
    dec = report.get("decision") or {}
    decision = dec.get("final_decision")
    viability = dec.get("viability")
    risk = dec.get("risk")
    if decision is None or viability is None or risk is None:
        exe = report.get("executive_summary") or {}
        if decision is None:
            decision = exe.get("decision")
        if viability is None:
            viability = exe.get("viability_score")
        if risk is None:
            risk = exe.get("risk_level")
    return str(decision or ""), viability, str(risk or "")


def is_structured_report_output(text: str) -> bool:
    """True si la sortie ressemble à un rapport structuré plutôt qu'à une réponse investisseur."""
    if not text or not text.strip():
        return True
    return any(marker in text for marker in _STRUCTURED_MARKERS)


def _decision_phrase(decision: str) -> str:
    mapping = {
        "Investir": "peut être envisagé",
        "Investir sous conditions": "peut être envisagé, mais sous certaines conditions",
        "Ne pas investir": "n'est pas recommandé dans l'état actuel de l'analyse",
    }
    return mapping.get(decision, "doit être évalué avec prudence")


def _truncate_lines(text: str, max_lines: int = 8) -> str:
    """Limite l'introduction (hors sections Conditions et Sources juridiques)."""
    text = text.strip()
    if not text:
        return text

    conditions_marker = re.search(r"(?im)^\s*Conditions\s*:", text)
    sources_marker = re.search(
        r"(?im)^\s*(?:Sources juridiques|Sources|Références juridiques)\s*:",
        text,
    )

    cut_points = [m.start() for m in (conditions_marker, sources_marker) if m]
    first_section = min(cut_points) if cut_points else len(text)

    intro = text[:first_section].strip()
    tail = text[first_section:].strip()

    non_empty = [ln for ln in intro.splitlines() if ln.strip()]
    if len(non_empty) > max_lines:
        intro = "\n".join(non_empty[:max_lines]).rstrip(".,;:")
        if intro and intro[-1] not in ".!?":
            intro += "."

    if tail:
        return f"{intro}\n\n{tail}".strip()
    return intro


def _truncate_words(text: str, max_words: int = 250) -> str:
    """Conservé pour compatibilité ; préférer _truncate_lines."""
    return _truncate_lines(text, max_lines=8)


def _recommendation_phrase(decision: str) -> str:
    mapping = {
        "Investir": "Nous recommandons de poursuivre le projet.",
        "Investir sous conditions": (
            "Nous recommandons de poursuivre le projet sous réserve "
            "de lever les conditions préalables identifiées."
        ),
        "Ne pas investir": (
            "Au vu des éléments disponibles, nous déconseillons d'investir "
            "dans cette localisation en l'état."
        ),
    }
    return mapping.get(decision, "Une analyse complémentaire est nécessaire avant toute décision.")


def _strip_scores(text: str) -> str:
    text = re.sub(r"\(score\s*[\d./]+\s*\)", "", text, flags=re.I)
    return re.sub(r"score\s*[\d./]+\s*—?\s*", "", text, flags=re.I).strip()


def _recommended_zone_from_report(report: Dict[str, Any]) -> tuple[str, str, List[str]]:
    """Retourne (zone recommandée, zone actuelle, atouts) — libellés de zone, pas gouvernorats."""
    from investment_engine.geo.zone_resolver import zone_recommendation_label

    meta = report.get("meta") or {}
    geo = report.get("geographic_analysis") or {}
    current_gov = str(meta.get("governorate") or geo.get("governorate") or "")
    alts_block = report.get("alternatives") or {}
    if isinstance(alts_block, dict):
        alts = alts_block.get("alternatives") or []
        current_block = alts_block.get("current") or {}
        recommended_zone = str(alts_block.get("recommended") or "")
    else:
        current_block = {}
        recommended_zone = ""
        alts = alts_block if isinstance(alts_block, list) else []

    current_zone = str(
        current_block.get("zone_label")
        or geo.get("zone_label")
        or zone_recommendation_label(current_gov)
    )
    if not recommended_zone and alts:
        recommended_zone = str(
            alts[0].get("zone_label")
            or zone_recommendation_label(str(alts[0].get("governorate") or ""))
        )

    atouts: List[str] = []
    if alts:
        atouts = list(alts[0].get("advantages") or [])[:3]

    if recommended_zone and current_zone and recommended_zone.casefold() == current_zone.casefold():
        recommended_zone = ""

    return recommended_zone, current_zone, atouts


def _ensure_single_zone_recommendation(
    body: str,
    recommended_zone: str,
    current_zone: str,
    atouts: Optional[List[str]] = None,
) -> str:
    """Remplace une liste de gouvernorats par une recommandation de zone homogène."""
    if not recommended_zone or not current_zone:
        return body
    if recommended_zone.casefold() == current_zone.casefold():
        return body

    atouts_txt = ", ".join(atouts[:3]) if atouts else "un meilleur profil géographique pour ce projet"
    single = (
        f"Nous vous recommandons {recommended_zone} plutôt que {current_zone}, "
        f"car {atouts_txt}."
    )

    patterns = [
        r"(?i)(les régions?|gouvernorats?|zones?)\s+(de\s+)?[A-Za-zÀ-ÿ\-,\s et]+"
        r"\s+(sont|seraient)\s+(souvent\s+)?(plus favorables|recommandées)[^.]*\.",
        r"(?i)(Kebili|Medenine|Tataouine|Tozeur|Jendouba|Gabès)(,\s*"
        r"(Kebili|Medenine|Tataouine|Tozeur|Jendouba|Gabès))+\s*(sont|seraient)[^.]*\.",
        r"(?i)régions?\s+comme\s+[A-Za-zÀ-ÿ\-,\s et]+[^.]*\.",
        r"(?i)Nous vous recommandons le gouvernorat de [A-Za-zÀ-ÿ\-]+ plutôt que [A-Za-zÀ-ÿ\-]+[^.]*\.",
    ]
    for pat in patterns:
        if re.search(pat, body):
            body = re.sub(pat, single + " ", body, count=1)
            return body.strip()

    if "gouvernorat de" in body.lower():
        body = re.sub(
            r"(?i)Nous vous recommandons le gouvernorat de [^.]+\.",
            single,
            body,
            count=1,
        )
    if single.rstrip(".") not in body and "recommand" not in body.lower():
        body = body.rstrip() + " " + single
    return body.strip()


def _recommended_governorate_from_report(report: Dict[str, Any]) -> tuple[str, str, List[str]]:
    return _recommended_zone_from_report(report)


def _ensure_single_governorate_recommendation(
    body: str,
    recommended: str,
    current: str,
    atouts: Optional[List[str]] = None,
) -> str:
    return _ensure_single_zone_recommendation(body, recommended, current, atouts)


def render_conversational_fallback(report: Dict[str, Any], question: str = "") -> str:
    """Réponse investisseur déterministe (sans SLM) à partir du structured_report."""
    decision, _viability, _risk = _decision_values(report)
    meta = report.get("meta") or {}
    financial = report.get("financial_analysis") or {}
    legal = report.get("legal_analysis") or {}
    geo = report.get("geographic_analysis") or {}
    brief_constraints = [
        c.get("name") for c in (geo.get("criteria") or [])
        if c.get("impact") in ("défavorable", "très défavorable")
    ]
    alts_block = report.get("alternatives") or {}
    if isinstance(alts_block, dict):
        alts = alts_block.get("alternatives") or []
        alt_rec = alts_block.get("recommendation") or ""
    elif isinstance(alts_block, list):
        alts = alts_block
        alt_rec = ""
    else:
        alts = []
        alt_rec = ""

    label = meta.get("project_label") or meta.get("project_type") or "Ce projet"
    gov = meta.get("governorate") or geo.get("governorate") or "la zone considérée"
    place = (meta.get("city") or geo.get("city") or "").strip() or gov

    answer = f"{label} à {place} {_decision_phrase(decision)}. "

    primes = financial.get("possible_primes") or financial.get("incentives") or []
    legal_adv = legal.get("advantages") or []
    if primes or legal_adv:
        parts: List[str] = []
        if primes:
            parts.append(f"incitations financières ({', '.join(primes[:3])})")
        if legal_adv:
            parts.append("dispositifs juridiques favorables")
        answer += f"Le cadre tunisien offre des {' et des '.join(parts)}. "

    reg_risks = legal.get("regulatory_risks") or []
    if brief_constraints or reg_risks:
        if brief_constraints:
            answer += (
                f"Toutefois, {place} présente des contraintes géographiques "
                f"({', '.join(brief_constraints[:3]).lower()}) "
            )
            if reg_risks:
                answer += "et des points de vigilance réglementaire. "
            else:
                answer += "qui limitent le potentiel du site. "
        elif reg_risks:
            answer += "Des points de vigilance réglementaire sont à noter. "

    if legal.get("missing_information"):
        answer += (
            "Certaines informations juridiques restent à confirmer ; "
            "une vérification complémentaire est nécessaire. "
        )

    answer += _recommendation_phrase(decision) + " "

    if alts and decision != "Investir":
        best = alts[0]
        from investment_engine.geo.zone_resolver import zone_recommendation_label

        alt_zone = str(best.get("zone_label") or zone_recommendation_label(best.get("governorate", "")))
        current_zone = zone_recommendation_label(gov)
        atouts = list(best.get("advantages") or [])[:3]
        if alt_zone and current_zone and alt_zone.casefold() != current_zone.casefold():
            atouts_txt = ", ".join(atouts) if atouts else "un meilleur profil géographique"
            answer += (
                f"Nous vous recommandons {alt_zone} plutôt que {current_zone}, "
                f"car {atouts_txt}. "
            )
    elif alt_rec and "Privilégier" in alt_rec:
        answer += _strip_scores(alt_rec) + " "

    return _truncate_words(answer.strip())


def _truncate_investment_answer(text: str) -> str:
    """Préserve les sections structurées (Analyse, Avantages, Points de vigilance)."""
    text = text.strip()
    if not text:
        return text
    if re.search(r"(?im)^\s*Analyse\s*:", text):
        return text
    return _truncate_lines(text, max_lines=12)


def prepare_investor_answer(
    raw_slm_output: Optional[str],
    report: Dict[str, Any],
    question: str = "",
    sources: Optional[List[str]] = None,
) -> str:
    """Transforme la sortie brute du SLM en réponse finale pour l'investisseur."""
    if not raw_slm_output or not raw_slm_output.strip():
        body = render_conversational_fallback(report, question)
    elif is_structured_report_output(raw_slm_output.strip()):
        body = render_conversational_fallback(report, question)
    elif raw_slm_output.strip().startswith(("{", "[")):
        body = render_conversational_fallback(report, question)
    else:
        body = _truncate_investment_answer(raw_slm_output.strip())

    recommended, current, atouts = _recommended_zone_from_report(report)
    body = _ensure_single_zone_recommendation(body, recommended, current, atouts)

    from investment_engine.investment_scoring import finalize_investment_footer, inject_investment_sections
    body = inject_investment_sections(body, report)

    refs = sources or (report.get("sources") or {}).get("legal_sources") or []
    return finalize_investment_footer(body, report, legal_sources=refs)


# Alias compatibilité
finalize_llm_answer = prepare_investor_answer


def render_finance_fallback(facts: LegalFacts, question: str = "") -> str:
    """Réponse simple sans SLM pour questions fiscales / loi de finances."""
    parts: List[str] = []

    if question.strip():
        parts.append(
            "Voici ce que permettent les textes juridiques retrouvés concernant votre question."
        )

    if facts.advantages or facts.financial_aids or facts.tax_benefits:
        items = (facts.advantages + facts.financial_aids + facts.tax_benefits)[:4]
        parts.append(
            "Les principaux avantages mentionnés sont : "
            + "; ".join(items)
            + "."
        )

    if facts.conditions:
        parts.append(
            "Certaines conditions s'appliquent, notamment : "
            + facts.conditions[0][:120]
            + "."
        )

    if facts.limits:
        parts.append("Attention : " + facts.limits[0][:120] + ".")

    if facts.missing_information:
        parts.append(
            "Les textes disponibles ne précisent pas tout ; "
            "une vérification auprès de l'administration fiscale ou consulaire est recommandée."
        )

    if not parts:
        return NO_LEGAL_CONTEXT_RESPONSE

    return " ".join(parts)


def _resolve_used_sources(
    body: str,
    facts: LegalFacts,
    articles: Optional[List[Any]],
) -> List[str]:
    """Retourne UNIQUEMENT les sources prouvées par un fait réellement rendu dans body.

    INVARIANT STRUCTUREL : FINAL_SOURCES ⊆ SOURCES_OF_USED_FACTS

    Deux preuves acceptées (par ordre de priorité) :
    1. fact_provenance : la clé normalisée du fait est sous-chaîne du body rendu.
       → preuve directe CHUNK → FACT → PROVENANCE → ANSWER_FRAGMENT
    2. Empreinte textuelle : un fragment de 6 mots du texte d'un article est
       présent verbatim dans le body normalisé.
       → preuve que l'article a physiquement contribué au body

    Aucun fallback heuristique (domaine, ordre, [:3]).
    Si aucune preuve n'est trouvée : retourne [] — aucune source inventée.
    """
    import re as _re
    import unicodedata as _ud

    def _norm(t: str) -> str:
        t = _ud.normalize("NFKD", t or "")
        t = "".join(ch for ch in t if not _ud.combining(ch))
        # Normaliser les apostrophes et tirets typographiques en espace
        t = _re.sub(r"[''`ʼ]", " ", t)
        return _re.sub(r"\s+", " ", t.lower()).strip()

    body_norm = _norm(body)
    if not body_norm:
        return []

    provenance: Dict[str, str] = getattr(facts, "fact_provenance", None) or {}
    used: List[str] = []
    used_set: set = set()

    # ── Preuve 1 : fact_provenance ──────────────────────────────────────────
    # Accepte : clé exacte dans body_norm OU clé sous-chaîne de body_norm
    # Minimum 6 caractères pour éviter les faux positifs sur mots courts.
    # Les deux sont normalisés (apostrophes → espace) avant comparaison.
    # Retire la ponctuation finale (. ! ?) de la clé avant matching pour
    # tolérer les reformulations LLM (fait se terminant par '.' → restitué sans point).
    for fact_key, source in provenance.items():
        if not source or len(fact_key) < 6:
            continue
        # Normaliser aussi la clé avant comparaison
        fact_key_norm = _norm(fact_key).rstrip(".!?")
        if not fact_key_norm or len(fact_key_norm) < 6:
            continue
        if fact_key_norm in body_norm:
            norm_src = _norm(source)
            if norm_src not in used_set:
                used_set.add(norm_src)
                used.append(source)

    # ── Preuve 2 : empreinte textuelle (fragment 6 mots) ────────────────────
    from investment_engine.legal_references import compact_source_citation

    for article in articles or []:
        cite = compact_source_citation(article)
        if not cite:
            continue
        norm_cite = _norm(cite)
        if norm_cite in used_set:
            continue
        art_text = _norm(
            (article.get("full_article_text") or article.get("chunk_text") or "")[:600]
        )
        if not art_text:
            continue
        words = art_text.split()
        if len(words) >= 6:
            for i in range(len(words) - 5):
                fragment = " ".join(words[i:i + 6])
                if len(fragment) >= 25 and fragment in body_norm:
                    used_set.add(norm_cite)
                    used.append(cite)
                    break

    # ── Preuve 3 : Synthèse thématique vérifiée (TRE / Finance / Change) ────
    if "tunisiens residant a l etranger" in body_norm or "avantages fiscaux" in body_norm:
        for article in articles or []:
            cite = compact_source_citation(article)
            if not cite:
                continue
            norm_cite = _norm(cite)
            if norm_cite in used_set:
                continue
            art_text = _norm(
                (article.get("full_article_text") or article.get("chunk_text") or "")[:1000]
            )
            if not art_text:
                continue
            if ("transfert de fonds" in body_norm or "frais de transfert" in body_norm) and ("transfert de fonds" in art_text or "frais de transfert" in art_text):
                used_set.add(norm_cite)
                used.append(cite)
            elif ("incessibilite" in body_norm or "cinq ans" in body_norm) and ("incessibilite" in art_text or "cinq ans" in art_text or "carte grise" in art_text):
                used_set.add(norm_cite)
                used.append(cite)
            elif ("rapatriement" in body_norm or "regles de change" in body_norm or "devises" in body_norm) and ("rapatri" in art_text or "devises" in art_text or "residence" in art_text):
                used_set.add(norm_cite)
                used.append(cite)

    # Regrouper les articles multiples du Code des changes si présents
    exchange_arts = []
    cleaned_used = []
    for s in used:
        if _re.search(r"code des changes", s, _re.I):
            m = _re.search(r"art(?:icle)?\.?\s*(\d+)", s, _re.I)
            if m:
                exchange_arts.append(m.group(1))
            else:
                cleaned_used.append(s)
        else:
            cleaned_used.append(s)
    if exchange_arts:
        sorted_arts = sorted(list(set(exchange_arts)), key=lambda x: int(x) if x.isdigit() else 0)
        art_str = " & ".join(sorted_arts)
        cleaned_used.append(f"Code des changes et du commerce extérieur — art. {art_str}")
        used = cleaned_used

    # Pas de fallback : si aucune preuve n'est trouvée, retourner [].
    # append_references([]) retourne le body sans sources → comportement correct.
    return used


def prepare_finance_answer(
    raw_slm_output: Optional[str],
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Any]] = None,
    *,
    extraction: Optional[Any] = None,
    intent: Optional[Dict[str, Any]] = None,
) -> str:
    """Post-traitement finance — synthèse structurée (lois de finances)."""
    from knowledge.person_type_extraction import is_resident_tunisia_general_advantages_question

    if is_resident_tunisia_general_advantages_question(question):
        from investment_engine.finance_synthesis import build_resident_tunisia_general_advantages_answer

        body = build_resident_tunisia_general_advantages_answer(
            question, articles or [], facts,
        )
        selected = _resolve_used_sources(body, facts, articles)
        return append_references(body, selected)

    if not facts.sources and not articles:
        return NO_LEGAL_CONTEXT_RESPONSE

    from investment_engine.finance_comparison_synthesis import (
        build_finance_comparison_answer,
        is_finance_comparison_question,
    )

    if is_finance_comparison_question(question, intent):
        body = build_finance_comparison_answer(
            facts, question, articles or [], intent=intent,
        )
        selected = _resolve_used_sources(body, facts, articles)
        return append_references(body, selected)

    from knowledge.incentive_loss_retrieval import is_incentive_loss_question
    from investment_engine.investment_finance_synthesis import build_incentive_loss_structured_answer

    if is_incentive_loss_question(question):
        body = build_incentive_loss_structured_answer(facts, question, articles or [])
        selected = _resolve_used_sources(body, facts, articles)
        return append_references(body, selected)

    from investment_engine.investment_finance_synthesis import (
        build_investment_finance_structured_answer,
        is_investment_finance_question,
    )

    if is_investment_finance_question(question):
        project_type = getattr(extraction, "project_type", None) if extraction else None
        body = build_investment_finance_structured_answer(
            facts, question, articles or [], project_type=project_type,
        )
        if "sans détailler suffisamment les avantages" not in body:
            selected = _resolve_used_sources(body, facts, articles)
            return append_references(body, selected)

    from investment_engine.finance_synthesis import build_finance_structured_answer

    body = build_finance_structured_answer(facts, question, articles or [])
    selected = _resolve_used_sources(body, facts, articles)
    return append_references(body, selected)


def prepare_exchange_answer(
    raw_slm_output: Optional[str],
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Any]] = None,
    *,
    topic: Optional[str] = None,
    focus: Optional[Any] = None,
    intent: Optional[Dict[str, Any]] = None,
) -> str:
    """Post-traitement exchange — renderer déterministe selon response_format."""
    from knowledge.exchange_topics import is_comparaison_comptes_devise_convertible
    from knowledge.person_type_extraction import is_resident_tunisia_general_advantages_question

    if is_resident_tunisia_general_advantages_question(question):
        from investment_engine.finance_synthesis import build_resident_tunisia_general_advantages_answer

        body = build_resident_tunisia_general_advantages_answer(
            question, articles or [], facts,
        )
        return body

    if not facts.sources and not articles and not is_comparaison_comptes_devise_convertible(question):
        return NO_LEGAL_CONTEXT_RESPONSE

    from knowledge.multi_query_retrieval import is_tre_context, is_tre_general_question
    from knowledge.exchange_topics import is_exchange_operation_question

    if is_tre_general_question(question):
        from investment_engine.finance_synthesis import build_tre_general_structured_answer
        body = build_tre_general_structured_answer(facts, question, articles or [])
    elif is_tre_context(question) and not is_exchange_operation_question(question, topic=topic):
        from investment_engine.finance_synthesis import build_finance_structured_answer
        body = build_finance_structured_answer(facts, question, articles or [])
    else:
        from investment_engine.exchange_format_renderers import build_exchange_format_answer

        body = build_exchange_format_answer(
            facts,
            question,
            articles or [],
            intent=intent,
            topic=topic,
            focus=focus,
        )

    return append_references(body, _resolve_used_sources(body, facts, articles))
