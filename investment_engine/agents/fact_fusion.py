"""Filtrage domaine, pertinence et unification des faits avant rendu."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from investment_engine.agents.base import (
    AdvantageTier,
    ArticleBlock,
    AdvantageApplicability,
    BusinessSynthesis,
    ConditionalAdvantage,
    Conflict,
    ConflictReasoning,
    CumulAnalysis,
    CumulCondition,
    DomainKnowledge,
    ExclusionReasoning,
    ExchangeReasoningSummary,
    LegalCaseSummary,
    LegalConfidence,
    LegalConflictDetail,
    LegalEvidence,
    LegalFactEntry,
    LegalOpinion,
    LegalReasoning,
    LegalRisk,
    LegalSpecificity,
    MergedResult,
    ReservedAdvantage,
)
from investment_engine.agents.legal_applicability import (
    APPLICABLE,
    APPLICABLE_SOUS_RESERVE,
    CONDITIONNEL,
    NON_APPLICABLE,
    annotate_advantages,
    evaluate_entry_applicability,
    extract_user_context,
    partition_by_applicability,
)
from investment_engine.agents.legal_case import LegalCase
from investment_engine.agents.legal_case_builder import build_legal_case
from investment_engine.agents.legal_explanation import (
    build_applicable_explanation,
    build_established_facts,
    build_reserved_explanation,
    build_shared_narratives,
    build_dossier_summary,
)
from investment_engine.agents.legal_intent import extract_legal_intent
from investment_engine.agents.answer_filter import AnswerFilter
from investment_engine.agents.legal_report import build_legal_report
from investment_engine.agents.exchange_reasoning import (
    ExchangeReasoning,
    build_exchange_reasoning,
)
from investment_engine.agents.fact_classifier import MIN_DISPLAY_QUESTION_SCORE
from investment_engine.agents.fact_dedupe import merge_fact_entries, normalize_label
from investment_engine.domain_detection import LegalDomain

MIN_PRESENTABLE_SCORE = MIN_DISPLAY_QUESTION_SCORE  # 0.35
MIN_LEGAL_RELEVANCE_SCORE = 0.42

# ---------------------------------------------------------------------------
# Pertinence juridique — GenericFact / LegalSpecificity
# ---------------------------------------------------------------------------

_GENERIC_LABEL_RE = re.compile(
    r"^(?:mesures?|dispositions?|incitations?|avantages?|mesures?\s+d['']?exon[ée]ration|"
    r"fiscalit[ée]|r[ée]gime(?:\s+pr[ée]f[ée]rentiel)?|dispositifs?|textes?|cadre\s+juridique)"
    r"(?:\s+(?:fiscales?|diverses?|g[ée]n[ée]rales?|applicables?|pr[ée]vues?|douaniers?))?$",
    re.I,
)

_GENERIC_TOKEN_RE = re.compile(
    r"\b(?:mesures?|dispositions?|incitations?|avantages?|fiscalit[ée]|r[ée]gime|dispositifs?)\b",
    re.I,
)

_SPECIFIC_LEGAL_OBJECT_RE = re.compile(
    r"prime\s+(?:de|d[''])\s*\w+|\bprime\s+(?:zdr|infrastructure|employabilit[ée]|durable|comp[ée]titivit[ée])|"
    r"exon[ée]ration\s+(?:de\s+l['']?)?(?:is|tva|imp[ôo]t|douane)|"
    r"cr[ée]dit\s+d['']imp[ôo]t|abattement\s+(?:fiscal|sur)|domiciliation|"
    r"subvention\s+(?:[àa]\s+l[''])?investissement|franchise\s+douani[èe]re|"
    r"prime\s+r[ée]gionale|\bzdr\b",
    re.I,
)

_HIGH_SPECIFICITY_RE = re.compile(
    r"prime\s+de\s+d[ée]veloppement\s+r[ée]gional|prime\s+d['']?infrastructure|"
    r"prime\s+(?:de\s+)?d[ée]veloppement\s+durable|prime\s+(?:de\s+)?employabilit[ée]|"
    r"exon[ée]ration\s+(?:de\s+l['']?)?(?:is|imp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s)|"
    r"exon[ée]ration\s+(?:de\s+la\s+)?tva|domiciliation\s+bancaire|"
    r"cr[ée]dit\s+d['']imp[ôo]t|abattement\s+fiscal",
    re.I,
)

_LOW_SPECIFICITY_RE = re.compile(
    r"^(?:mesures?\s+fiscales?|dispositions?\s+fiscales?|dispositions?\s+g[ée]n[ée]rales?|"
    r"incitations?\s+diverses?|"
    r"avantages?\s+(?:fiscaux?|divers?)|mesures?\s+diverses?|mesures?\s+d['']?exon[ée]ration)$",
    re.I,
)

_ADVANTAGE_CANONICAL_KEYS: Dict[str, str] = {
    "prime regionale": "prime_developpement_regional",
    "prime zdr": "prime_developpement_regional",
    "prime de developpement regional": "prime_developpement_regional",
    "prime de developpement regional pour les projets en zdr": "prime_developpement_regional",
    "prime d investissement pour les projets en zone de developpement regional": "prime_developpement_regional",
    "prime infrastructure": "prime_infrastructure",
    "prime d infrastructure": "prime_infrastructure",
    "prime de infrastructure": "prime_infrastructure",
    "prime de developpement durable": "prime_developpement_durable",
    "prime durable": "prime_developpement_durable",
    "prime employabilite": "prime_employabilite",
    "prime de developpement de la capacite d employabilite": "prime_employabilite",
    "prime de competitivite": "prime_competitivite",
    "exoneration is": "exoneration_is",
    "exoneration de l impot sur les societes": "exoneration_is",
    "exoneration tva": "exoneration_tva",
    "exoneration de la tva": "exoneration_tva",
    "avantages fiscaux au profit des tunisiens residant a l etranger": "avantages_fiscaux_tre",
    "avantages fiscaux au profit des tunisiens residants a l etranger": "avantages_fiscaux_tre",
    "avantages fiscaux au profit des tunisiens residents a l etranger": "avantages_fiscaux_tre",
    "revision des avantages fiscaux au profit des tunisiens residant a l etranger": "avantages_fiscaux_tre",
    "revision des avantages fiscaux au profit des tunisiens residants a l etranger": "avantages_fiscaux_tre",
    "revision des avantages fiscaux": "avantages_fiscaux_tre",
    "avantages fiscaux tre": "avantages_fiscaux_tre",
    "exoneration fiscale tre": "avantages_fiscaux_tre",
}

_ADVANTAGE_PREFERRED_LABELS: Dict[str, str] = {}


def _fact_display_text(entry: LegalFactEntry) -> str:
    return " ".join(
        p for p in (entry.label, entry.description, entry.text, entry.nature) if p
    ).strip()


def is_generic_fact(entry: LegalFactEntry) -> bool:
    """GenericFact — libellé sans objet juridique précis."""
    if not entry or not entry.text:
        return True
    if entry.fact_type not in ("advantage", "beneficiary", "other"):
        return False
    label = (entry.label or entry.text or "").strip()
    if " : " in label:
        label = label.split(" : ", 1)[0].strip()
    if _GENERIC_LABEL_RE.match(label):
        return True
    if _LOW_SPECIFICITY_RE.match(label):
        return True
    norm = _normalize(label)
    if norm in _ADVANTAGE_CANONICAL_KEYS:
        return False
    if _SPECIFIC_LEGAL_OBJECT_RE.search(label):
        return False
    if _HIGH_SPECIFICITY_RE.search(label):
        return False
    tokens = set(norm.split())
    generic_tokens = {"mesures", "mesure", "dispositions", "disposition", "incitations",
                      "incitation", "avantages", "avantage", "fiscalite", "regime", "dispositifs"}
    if tokens and tokens <= generic_tokens | {"fiscales", "fiscale", "fiscaux", "diverses", "divers", "generales"}:
        return True
  # If only generic words and no specific object in full text
    full = _normalize(_fact_display_text(entry))
    if _GENERIC_TOKEN_RE.search(full) and not _SPECIFIC_LEGAL_OBJECT_RE.search(full):
        if len(full.split()) <= 5:
            return True
    return False


def classify_legal_specificity(entry: LegalFactEntry) -> str:
    """LegalSpecificity — HIGH si objet juridique nommé, LOW si générique."""
    if is_generic_fact(entry):
        return LegalSpecificity.LOW
    text = _fact_display_text(entry)
    if _HIGH_SPECIFICITY_RE.search(text):
        return LegalSpecificity.HIGH
    if _SPECIFIC_LEGAL_OBJECT_RE.search(text):
        return LegalSpecificity.HIGH
    if _LOW_SPECIFICITY_RE.search((entry.label or entry.text or "").strip()):
        return LegalSpecificity.LOW
    if entry.fact_type in ("condition", "obligation", "restriction", "loss_of_benefits"):
        return LegalSpecificity.MEDIUM
    if len(_normalize(entry.label or entry.text or "").split()) <= 3:
        return LegalSpecificity.LOW
    return LegalSpecificity.MEDIUM


def compute_legal_precision(entry: LegalFactEntry) -> float:
    """Précision juridique : présence d'un objet normatif identifiable."""
    if is_generic_fact(entry):
        return 0.0
    text = _fact_display_text(entry)
    if _HIGH_SPECIFICITY_RE.search(text):
        return 1.0
    if _SPECIFIC_LEGAL_OBJECT_RE.search(text):
        return 0.85
    if entry.sources:
        return 0.55
    words = len(_normalize(entry.label or entry.text or "").split())
    if words >= 5:
        return 0.5
    return 0.25


def _rerank_score_for_entry(
    entry: LegalFactEntry,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> float:
    if not articles:
        return entry.score or 0.0
    try:
        from investment_engine.legal_references import compact_source_citation
    except ImportError:
        return entry.score or 0.0
    source_set = {_normalize(s) for s in (entry.sources or []) if s}
    scores: List[float] = []
    for article in articles:
        label = compact_source_citation(article)
        if _normalize(label) in source_set or any(
            _normalize(label) in _normalize(s) or _normalize(s) in _normalize(label)
            for s in (entry.sources or [])
        ):
            rs = article.get("rerank_score")
            if rs is not None:
                scores.append(float(rs))
    if scores:
        return max(0.0, min(1.0, sum(scores) / len(scores)))
    return entry.score or 0.0


def compute_legal_relevance_score(
    entry: LegalFactEntry,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> float:
    """Score composite de pertinence juridique."""
    if not entry or not entry.text:
        return 0.0
    if is_generic_fact(entry):
        return 0.0

    specificity = classify_legal_specificity(entry)
    specificity_val = {
        LegalSpecificity.HIGH: 1.0,
        LegalSpecificity.MEDIUM: 0.6,
        LegalSpecificity.LOW: 0.15,
    }.get(specificity, 0.3)

    precision = compute_legal_precision(entry)
    n_sources = len(entry.sources or [])
    source_bonus = min(n_sources / 3.0, 1.0)
    q_match = 1.0 if entry.question_match else 0.0
    q_score = entry.question_score or 0.0
    importance = entry.importance or 0.0
    score = entry.score or 0.0
    rerank = _rerank_score_for_entry(entry, articles)

    composite = (
        q_match * 0.15
        + q_score * 0.20
        + importance * 0.15
        + score * 0.15
        + rerank * 0.10
        + specificity_val * 0.15
        + precision * 0.05
        + source_bonus * 0.05
    )
    return max(0.0, min(1.0, composite))


def enrich_legal_relevance(
    entry: LegalFactEntry,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> LegalFactEntry:
    """Calcule et attache legal_relevance_score et legal_specificity."""
    entry.legal_specificity = classify_legal_specificity(entry)
    entry.legal_relevance_score = compute_legal_relevance_score(entry, articles)
    return entry


def enrich_legal_relevance_batch(
    entries: Iterable[LegalFactEntry],
    articles: Optional[List[Dict[str, Any]]] = None,
) -> List[LegalFactEntry]:
    return [enrich_legal_relevance(e, articles) for e in (entries or []) if e and e.text]


def is_legally_relevant_fact(
    entry: LegalFactEntry,
    *,
    strict: bool = False,
) -> bool:
    """Fait conservé après filtrage qualité juridique."""
    if not entry or not entry.text or entry.fact_type == "other":
        return False
    if entry.fact_type in ("description", "definition"):
        return False
    if is_generic_fact(entry):
        return False
    threshold = MIN_LEGAL_RELEVANCE_SCORE if strict else MIN_PRESENTABLE_SCORE
    relevance = entry.legal_relevance_score or compute_legal_relevance_score(entry)
    if entry.fact_type in ("advantage", "beneficiary"):
        specificity = entry.legal_specificity or classify_legal_specificity(entry)
        if specificity == LegalSpecificity.LOW:
            return False if strict else relevance >= threshold
        # HIGH / MEDIUM : conserver même si question_score a été déprimé
        # (ex. question « avantages et obligations » → focus obligations).
        if specificity in (LegalSpecificity.HIGH, LegalSpecificity.MEDIUM):
            return True
        return relevance >= threshold
    if relevance < threshold:
        return False
    if entry.fact_type in ("obligation", "procedure", "restriction"):
        if entry.legal_specificity == LegalSpecificity.HIGH:
            return relevance >= 0.30
        if entry.fact_type in ("obligation", "procedure") and "exchange" in (entry.domains or []):
            return relevance >= 0.30 and bool(entry.sources)
    return True


def filter_legally_relevant_facts(
    entries: Iterable[LegalFactEntry],
    *,
    strict: bool = False,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> List[LegalFactEntry]:
    enriched = enrich_legal_relevance_batch(entries, articles)
    return [e for e in enriched if is_legally_relevant_fact(e, strict=strict)]


def _canonical_advantage_key(entry: LegalFactEntry) -> str:
    label = entry.label or entry.text or ""
    if " : " in label:
        label = label.split(" : ", 1)[0]
    norm = _normalize(label)
    return _ADVANTAGE_CANONICAL_KEYS.get(norm, norm)


def merge_similar_advantages(entries: Iterable[LegalFactEntry]) -> List[LegalFactEntry]:
    """Fusionne avantages synonymes (Prime ZDR → Prime de développement régional)."""
    buckets: Dict[str, List[LegalFactEntry]] = {}
    order: List[str] = []
    for entry in entries or []:
        if not entry or not entry.text:
            continue
        if entry.fact_type not in ("advantage", "beneficiary"):
            continue
        key = _canonical_advantage_key(entry)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(entry)

    merged: List[LegalFactEntry] = []
    for key in order:
        group = buckets[key]
        if len(group) == 1:
            merged.append(group[0])
            continue
        base = group[0]
        for other in group[1:]:
            for src in other.sources or []:
                if src and src not in (base.sources or []):
                    base.sources.append(src)
            base.sources = sort_sources_by_priority(base.sources)
            base.score = max(base.score, other.score)
            base.question_score = max(base.question_score, other.question_score)
            base.importance = max(base.importance, other.importance)
            base.question_match = base.question_match or other.question_match
            for d in other.domains or []:
                if d not in (base.domains or []):
                    base.domains.append(d)
            for cond in other.conditions or []:
                if cond and cond not in (base.conditions or []):
                    base.conditions.append(cond)
            for ben in other.beneficiaries or []:
                if ben and ben not in (base.beneficiaries or []):
                    base.beneficiaries.append(ben)
            for exc in getattr(other, "exceptions", None) or []:
                if exc and exc not in (base.exceptions or []):
                    base.exceptions.append(exc)
            if other.description and (
                not base.description or len(other.description) > len(base.description or "")
            ):
                base.description = other.description
            # Conserver le label ancré dans le texte (pas un catalogue)
            if other.label and (
                not base.label or len(other.label) > len(base.label or "")
            ):
                if not re.search(
                    r"r[ée]gime\s+pr[ée]f[ée]rentiel|"
                    r"importation\s+de\s+biens\s+d['']?[ée]quipement",
                    other.label,
                    re.I,
                ):
                    base.label = other.label
        if base.label and base.description:
            base.text = f"{base.label} : {base.description}"
        merged.append(base)
    return merged


def filter_article_blocks(blocks: List[ArticleBlock]) -> List[ArticleBlock]:
    """Conserve uniquement les articles qui apportent une réponse concrète."""
    out: List[ArticleBlock] = []
    for block in blocks or []:
        if not block or not block.has_content:
            continue
        has_relevant = False
        for entry in (
            list(block.advantages or [])
            + list(block.conditions or [])
            + list(block.limits or [])
            + list(block.obligations or [])
        ):
            if is_generic_fact(entry):
                continue
            rel = entry.legal_relevance_score or compute_legal_relevance_score(entry)
            min_thr = MIN_LEGAL_RELEVANCE_SCORE if entry.fact_type in ("advantage", "beneficiary") else MIN_PRESENTABLE_SCORE
            if rel >= min_thr:
                has_relevant = True
                break
            if entry.fact_type in ("condition", "obligation", "restriction", "loss_of_benefits") and rel >= 0.30:
                has_relevant = True
                break
        if not has_relevant:
            continue
        block.advantages = [
            e for e in (block.advantages or [])
            if not is_generic_fact(e) and is_legally_relevant_fact(e, strict=True)
        ]
        block.conditions = [
            e for e in (block.conditions or [])
            if not is_generic_fact(e) and is_legally_relevant_fact(e)
        ]
        block.limits = [
            e for e in (block.limits or [])
            if not is_generic_fact(e) and is_legally_relevant_fact(e)
        ]
        block.obligations = [
            e for e in (block.obligations or [])
            if not is_generic_fact(e) and is_legally_relevant_fact(e)
        ]
        if block.advantages or block.conditions or block.limits or block.obligations:
            out.append(block)
    return sort_article_blocks(out)


def build_business_synthesis(
    question: str,
    domain_views: List[DomainKnowledge],
    unified_conditions: List[str],
    merged_advantages: List[LegalFactEntry],
    project: Optional[Any] = None,
) -> BusinessSynthesis:
    """Synthèse métier : quels avantages, pourquoi, conditions, limites."""
    all_advantages: List[LegalFactEntry] = []
    for view in domain_views or []:
        all_advantages.extend(view.advantages or [])
    all_advantages.extend(merged_advantages or [])
    user_ctx = extract_user_context(question, project)
    for entry in all_advantages:
        if entry.fact_type in ("advantage", "beneficiary"):
            evaluate_entry_applicability(entry, question, project, user_ctx=user_ctx)

    specific = [
        e for e in all_advantages
        if getattr(e, "applicability_status", APPLICABLE) == APPLICABLE
        and (
            e.legal_specificity == LegalSpecificity.HIGH
            or (e.legal_relevance_score or 0) >= MIN_LEGAL_RELEVANCE_SCORE
        )
    ]
    specific = sorted(
        [e for e in specific if not is_generic_fact(e)],
        key=lambda e: -(e.legal_relevance_score or e.score),
    )
    key_labels: List[str] = []
    seen: Set[str] = set()
    for entry in specific[:6]:
        label = (entry.label or entry.text or "").strip().rstrip(".")
        if " : " in label:
            label = label.split(" : ", 1)[0].strip()
        key = _normalize(label)
        if not key or key in seen:
            continue
        seen.add(key)
        key_labels.append(label)

    if key_labels:
        conditional_count = sum(
            1 for e in all_advantages
            if getattr(e, "applicability_status", "") == CONDITIONNEL
        )
        if conditional_count and not key_labels:
            advantages_summary = (
                "Des dispositifs juridiques ont été identifiés dans les textes consultés, "
                "mais leur applicabilité immédiate n'est pas confirmée au regard de votre question."
            )
        else:
            advantages_summary = (
                "Les dispositifs juridiquement applicables identifiés sont : "
                + ", ".join(key_labels[:5])
                + "."
            )
            if conditional_count:
                advantages_summary += (
                    f" D'autres avantages ({conditional_count}) existent sous conditions "
                    "non mentionnées dans votre question."
                )
    else:
        advantages_summary = "Aucun avantage suffisamment précis n'a été retenu dans les extraits consultés."

    traits = [t.casefold() for t in (project.traits if project else [])]
    why_parts: List[str] = []
    if any("export" in t for t in traits):
        why_parts.append("le statut exportateur")
    if any("développement régional" in t or "zdr" in t for t in traits):
        why_parts.append("l'implantation en zone de développement régional")
    if re.search(r"\btva\b", question, re.I):
        why_parts.append("la question porte sur la TVA")
    elif re.search(r"\bis\b|impôt sur les sociétés", question, re.I):
        why_parts.append("la question porte sur l'impôt sur les sociétés")
    if why_parts:
        why_summary = "L'analyse porte notamment sur " + ", ".join(why_parts) + "."
    else:
        why_summary = "L'analyse s'appuie sur les textes consultés et leur articulation."

    if unified_conditions:
        conditions_summary = (
            "Les conditions d'application retenues sont : "
            + "; ".join(unified_conditions[:4])
            + "."
        )
    else:
        conditions_summary = "Les conditions propres à chaque texte doivent être vérifiées."

    limits: List[str] = []
    for view in domain_views or []:
        for entry in (view.restrictions or []) + (view.loss_of_benefits or []):
            if is_generic_fact(entry):
                continue
            label = (entry.label or entry.text or "").strip().rstrip(".")
            if label and label not in limits:
                limits.append(label)
    if limits:
        limits_summary = "Les limites identifiées : " + "; ".join(limits[:3]) + "."
    else:
        limits_summary = "Aucune limite spécifique n'a été isolée dans les extraits."

    return BusinessSynthesis(
        advantages_summary=advantages_summary,
        why_summary=why_summary,
        conditions_summary=conditions_summary,
        limits_summary=limits_summary,
        key_advantages=key_labels,
    )


_FINANCE_CONTENT_RE = re.compile(
    r"exon[ée]ration|abattement|franchise\s+fiscale|\btva\b|"
    r"imp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s|\bis\b|"
    r"droit(?:s)?\s+de\s+douane|douanier|loi\s+de\s+finances|mesure\s+fiscale|"
    r"cr[ée]dit\s+d['']imp[ôo]t|r[ée]duction\s+fiscale|taxe\s+sur|"
    r"franchise\s+douani[èe]re\s+(?:fiscale|à\s+l['']import)",
    re.I,
)

_INVESTMENT_CONTENT_RE = re.compile(
    r"prime\s+d['']?|prime\s+de|subvention|incitation|"
    r"d[ée]veloppement\s+r[ée]gional|\bzdr\b|comp[ée]titivit[ée]|"
    r"infrastructure|employabilit[ée]|d[ée]veloppement\s+durable|"
    r"agrément\s+d['']investissement|aide\s+financi[èe]re\s+[àa]\s+l['']investissement|"
    r"loi\s+(?:n[°o]|sur)\s+l['']investissement",
    re.I,
)

_EXCHANGE_ONLY_RE = re.compile(
    r"domiciliation|rapatriement|devise|code\s+des\s+changes|justificatif",
    re.I,
)
_INVESTMENT_ONLY_RE = re.compile(
    r"prime\s+de\s+comp[ée]titivit[ée]|prime\s+d['']investissement|"
    r"prime\s+d['']infrastructure|agrément\s+d['']investissement|"
    r"subvention\s+[àa]\s+l['']investissement",
    re.I,
)
_FINANCE_ONLY_RE = re.compile(
    r"exon[ée]ration.{0,40}(?:imp[ôo]t|is\b)|\btva\b|abattement\s+fiscal|"
    r"cr[ée]dit\s+d['']imp[ôo]t|loi\s+de\s+finances",
    re.I,
)

_EXCHANGE_CONTENT_RE = re.compile(
    r"domiciliation|rapatriement|devise|code\s+des\s+changes|justificatif|"
    r"compte\s+en\s+devises|recettes\s+en\s+devises|transfert\s+de\s+devises|"
    r"commerce\s+ext[ée]rieur|convertible",
    re.I,
)


def _normalize(text: str) -> str:
    return normalize_label(text)


def infer_content_domain(text: str, *, fact_type: str = "advantage") -> Optional[LegalDomain]:
    """Classifie le contenu sémantique d'un fait (indépendamment de l'agent source)."""
    raw = text or ""
    if not raw.strip():
        return None

    scores = {
        "finance": len(_FINANCE_CONTENT_RE.findall(raw)),
        "investment": len(_INVESTMENT_CONTENT_RE.findall(raw)),
        "exchange": len(_EXCHANGE_CONTENT_RE.findall(raw)),
    }

    if fact_type in ("obligation", "procedure", "restriction") and scores["exchange"] > 0:
        return "exchange"

    best_score = max(scores.values())
    if best_score == 0:
        return None

    if scores["investment"] > 0 and scores["finance"] > 0 and re.search(r"\bprime\b", raw, re.I):
        return "investment"

    winners = [d for d, s in scores.items() if s == best_score]
    if len(winners) == 1:
        return winners[0]  # type: ignore[return-value]

    if fact_type in ("obligation", "procedure", "restriction") and "exchange" in winners:
        return "exchange"
    if "investment" in winners and re.search(r"prime|subvention|incitation", raw, re.I):
        return "investment"
    if "finance" in winners and re.search(r"exon|fiscal|tva|\bis\b", raw, re.I):
        return "finance"
    return winners[0]  # type: ignore[return-value]


def fact_belongs_to_domain(entry: LegalFactEntry, domain: LegalDomain) -> bool:
    """True si le fait relève du corpus attendu pour ce domaine."""
    if not entry or not entry.text:
        return False

    from investment_engine.agents.fact_dedupe import filter_sources_for_domain

    text = " ".join(
        part for part in (entry.label, entry.description, entry.text) if part
    )

    if domain == "finance" and _INVESTMENT_ONLY_RE.search(text):
        return False
    if domain == "investment" and _FINANCE_ONLY_RE.search(text):
        return False
    if domain == "exchange" and entry.fact_type in ("advantage", "beneficiary"):
        if (_FINANCE_CONTENT_RE.search(text) or _INVESTMENT_CONTENT_RE.search(text)):
            if not _EXCHANGE_CONTENT_RE.search(text):
                return False

    inferred = infer_content_domain(text, fact_type=entry.fact_type or "advantage")

    domain_sources = filter_sources_for_domain(entry.sources or [], domain)
    foreign_sources = [
        src
        for other in ("finance", "investment", "exchange")
        if other != domain
        for src in filter_sources_for_domain(entry.sources or [], other)
    ]

    if domain_sources and not foreign_sources:
        return True

    if inferred is None:
        return (entry.domains or [domain])[0] == domain

    if inferred == domain:
        return True

    if len(entry.domains or []) > 1 and domain in entry.domains:
        return True

    if not (entry.sources or []):
        return (entry.domains or [domain])[0] == domain

    if domain == "investment" and inferred == "finance":
        return False
    if domain == "finance" and inferred == "investment":
        return False
    if domain == "exchange" and inferred in ("finance", "investment"):
        if entry.fact_type in ("advantage", "beneficiary"):
            return False
    if domain in ("finance", "investment") and inferred == "exchange":
        if entry.fact_type in ("advantage", "beneficiary"):
            return False
    return False


def is_presentable_fact(entry: LegalFactEntry) -> bool:
    """Fait affichable dans synthèse / recommandations (pertinence juridique)."""
    if not entry or not entry.text or entry.fact_type == "other":
        return False
    if entry.fact_type in ("description", "definition"):
        return False
    if is_generic_fact(entry):
        return False
    relevance = entry.legal_relevance_score or compute_legal_relevance_score(entry)
    if entry.fact_type in ("advantage", "beneficiary"):
        specificity = entry.legal_specificity or classify_legal_specificity(entry)
        if specificity == LegalSpecificity.LOW:
            return False
        if specificity in (LegalSpecificity.HIGH, LegalSpecificity.MEDIUM):
            return True
        if relevance < MIN_LEGAL_RELEVANCE_SCORE:
            return False
        return entry.question_match or relevance >= 0.50
    if relevance < MIN_PRESENTABLE_SCORE:
        return False
    return True


def has_legal_proof(entry: LegalFactEntry) -> bool:
    """Preuve juridique explicite (au moins une source citée)."""
    return bool(entry.sources)


def filter_presentable_facts(entries: Iterable[LegalFactEntry]) -> List[LegalFactEntry]:
    from investment_engine.agents.advantage_lifecycle_trace import (
        adv_lifecycle_enabled,
        explain_presentable_rejection,
        log_entries,
        log_filter_diff,
    )

    before = [e for e in (entries or []) if e]
    kept = [e for e in before if is_presentable_fact(e)]
    if adv_lifecycle_enabled():
        adv_before = [e for e in before if getattr(e, "fact_type", "") in ("advantage", "beneficiary")]
        if adv_before:
            adv_kept = [e for e in kept if getattr(e, "fact_type", "") in ("advantage", "beneficiary")]
            log_filter_diff(
                fonction="filter_presentable_facts",
                before=adv_before,
                after=adv_kept,
                reason_fn=explain_presentable_rejection,
            )
            log_entries("7.presentable_advantages", adv_kept)
    return kept


def filter_domain_facts(
    entries: Iterable[LegalFactEntry],
    domain: LegalDomain,
) -> List[LegalFactEntry]:
    return [e for e in entries if fact_belongs_to_domain(e, domain)]


def _condition_key(text: str) -> str:
    return _normalize(text)


def unify_domain_conditions(view: DomainKnowledge) -> DomainKnowledge:
    """Conditions uniques — retirées des avantages si déjà listées."""
    pooled: List[LegalFactEntry] = list(view.conditions or [])
    seen: Set[str] = {_condition_key(c.label or c.text) for c in pooled if c.text}

    for adv in view.advantages or []:
        if not (adv.sources or []):
            continue
        for cond in list(adv.conditions or []):
            key = _condition_key(cond)
            if not key or key in seen:
                continue
            seen.add(key)
            pooled.append(
                LegalFactEntry(
                    text=cond,
                    label=cond.rstrip("."),
                    fact_type="condition",
                    domains=list(adv.domains or []),
                    sources=list(adv.sources or []),
                )
            )
        adv.conditions = []

    for ben in view.beneficiaries or []:
        ben.conditions = []

    view.conditions = merge_fact_entries(pooled)
    return view


def merge_advantages_with_sources(entries: Iterable[LegalFactEntry]) -> List[LegalFactEntry]:
    """Fusion sémantique finale avec agrégation des sources."""
    return merge_fact_entries(list(entries or []))


# ---------------------------------------------------------------------------
# Déduplication globale (label, nature, description, sources)
# ---------------------------------------------------------------------------

def fact_dedupe_key(entry: LegalFactEntry, *, include_sources: bool = True) -> Tuple[str, ...]:
    label = _normalize(entry.label or entry.text or "")
    nature = _normalize(entry.nature or entry.fact_type or "")
    desc = _normalize(entry.description or "")
    if not include_sources:
        return (label, nature, desc)
    sources = tuple(sorted(_normalize(s) for s in (entry.sources or []) if s))
    return (label, nature, desc, sources)


def dedupe_fact_list(entries: Iterable[LegalFactEntry]) -> List[LegalFactEntry]:
    """Dédoublonne en fusionnant les sources des faits équivalents."""
    merged: Dict[Tuple[str, ...], LegalFactEntry] = {}
    order: List[Tuple[str, ...]] = []
    for entry in entries or []:
        if not entry or not entry.text:
            continue
        semantic_key = fact_dedupe_key(entry, include_sources=False)
        if semantic_key in merged:
            existing = merged[semantic_key]
            for src in entry.sources or []:
                if src and src not in (existing.sources or []):
                    existing.sources.append(src)
            existing.sources = sort_sources_by_priority(existing.sources)
            existing.score = max(existing.score, entry.score)
            existing.question_score = max(existing.question_score, entry.question_score)
            existing.importance = max(existing.importance, entry.importance)
            existing.question_match = existing.question_match or entry.question_match
            existing.legal_relevance_score = max(
                existing.legal_relevance_score or 0, entry.legal_relevance_score or 0,
            )
            continue
        clone = LegalFactEntry(
            text=entry.text,
            domains=list(entry.domains or []),
            sources=sort_sources_by_priority(entry.sources or []),
            conditions=list(entry.conditions or []),
            fact_type=entry.fact_type,
            category=entry.category,
            label=entry.label,
            nature=entry.nature,
            description=entry.description,
            beneficiaries=list(entry.beneficiaries or []),
            exceptions=list(getattr(entry, "exceptions", None) or []),
            relevance=entry.relevance,
            question_match=entry.question_match,
            question_score=entry.question_score,
            importance=entry.importance,
            score=entry.score,
            legal_relevance_score=entry.legal_relevance_score,
            legal_specificity=entry.legal_specificity,
        )
        merged[semantic_key] = clone
        order.append(semantic_key)
    return [merged[k] for k in order]


def dedupe_string_list(items: Iterable[str]) -> List[str]:
    seen: Set[str] = set()
    out: List[str] = []
    for item in items or []:
        key = _normalize(item or "")
        if not key or key in seen:
            continue
        seen.add(key)
        out.append((item or "").strip())
    return out


def _resolve_article_key(
    entry: LegalFactEntry,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> Optional[str]:
    """Résout la référence article à partir des sources ou des métadonnées index."""
    for src in sort_sources_by_priority(entry.sources or []):
        key = normalize_article_ref(src)
        if key:
            return key

    if not articles:
        return None

    try:
        from investment_engine.legal_references import compact_source_citation
    except ImportError:
        return None

    needle_words = set(_normalize(
        " ".join(p for p in (entry.label, entry.description, entry.text) if p)
    ).split())
    if not needle_words:
        return None

    best_key: Optional[str] = None
    best_score = 0
    for article in articles:
        label = compact_source_citation(article)
        bundle = _normalize(
            " ".join(str(article.get(k) or "") for k in ("chunk_text", "theme", "title", "full_article_text"))
        )
        if not bundle:
            continue
        overlap = len(needle_words & set(bundle.split()))
        if overlap > best_score:
            best_score = overlap
            best_key = normalize_article_ref(label)
    if best_score >= 2 and best_key:
        return best_key
    return None


_INVALID_ARTICLE_REFS = frozenset({"_sans_article_", "sans article", ""})


# ---------------------------------------------------------------------------
# Priorité des sources juridiques
# ---------------------------------------------------------------------------

_SOURCE_TYPE_RANK: Tuple[Tuple[re.Pattern, int, str], ...] = (
    (re.compile(r"loi\s+(?:de\s+finances|n[°o])|portant\s+loi", re.I), 100, "loi"),
    (re.compile(r"code\s+des\s+changes", re.I), 95, "code"),
    (re.compile(r"d[ée]cret", re.I), 80, "decret"),
    (re.compile(r"arr[êe]t[ée]", re.I), 60, "arrete"),
    (re.compile(r"circulaire", re.I), 40, "circulaire"),
    (re.compile(r"guide|note\s+informativ", re.I), 20, "guide"),
)


def classify_source_type(source: str) -> str:
    raw = source or ""
    for pattern, _, label in _SOURCE_TYPE_RANK:
        if pattern.search(raw):
            return label
    return "other"


def source_priority_rank(source: str) -> int:
    raw = source or ""
    for pattern, rank, _ in _SOURCE_TYPE_RANK:
        if pattern.search(raw):
            return rank
    return 10


def sort_sources_by_priority(sources: Iterable[str]) -> List[str]:
    ordered = sorted(
        dict.fromkeys(s for s in (sources or []) if s),
        key=lambda s: (-source_priority_rank(s), s.casefold()),
    )
    return ordered


def primary_source(sources: Iterable[str]) -> str:
    ranked = sort_sources_by_priority(sources)
    return ranked[0] if ranked else ""


def merge_entry_with_source_priority(entries: List[LegalFactEntry]) -> LegalFactEntry:
    """Conserve libellé/description de la source la plus forte, fusionne les références."""
    if not entries:
        return LegalFactEntry(text="")
    ranked = sorted(
        entries,
        key=lambda e: -source_priority_rank(primary_source(e.sources)),
    )
    base = ranked[0]
    all_sources: List[str] = []
    for entry in ranked:
        all_sources.extend(entry.sources or [])
    base.sources = sort_sources_by_priority(all_sources)
    for entry in ranked[1:]:
        if not base.description and entry.description:
            base.description = entry.description
        if len(entry.description or "") > len(base.description or ""):
            if source_priority_rank(primary_source(entry.sources)) >= source_priority_rank(
                primary_source(base.sources)
            ):
                base.description = entry.description
        for d in entry.domains or []:
            if d not in (base.domains or []):
                base.domains.append(d)
    return base


_ARTICLE_REF_RE = re.compile(
    r"^(?P<doc>.+?)(?:\s*[—,]\s*art\.?\s*(?P<art>[\w\-]+))?\s*$",
    re.I,
)


def normalize_article_ref(source: str) -> str:
    raw = re.sub(r"\s+", " ", (source or "").strip())
    if not raw:
        return ""
    match = _ARTICLE_REF_RE.match(raw)
    if not match:
        return raw
    doc = match.group("doc").strip()
    art = (match.group("art") or "").strip()
    if art:
        return f"{doc} — art. {art}"
    return doc


def document_title_from_ref(article_ref: str) -> str:
    ref = article_ref or ""
    if " — art." in ref:
        return ref.split(" — art.", 1)[0].strip()
    return ref


# ---------------------------------------------------------------------------
# Fusion par article
# ---------------------------------------------------------------------------

def _assign_fact(
    buckets: Dict[str, ArticleBlock],
    entry: LegalFactEntry,
    attr: str,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> None:
    if not entry or not entry.text:
        return
    key = _resolve_article_key(entry, articles)
    if not key or key.casefold() in _INVALID_ARTICLE_REFS:
        return
    block = buckets.get(key)
    if block is None:
        block = ArticleBlock(
            article_ref=key,
            document_title=document_title_from_ref(key),
        )
        buckets[key] = block
    bucket: List[LegalFactEntry] = getattr(block, attr)
    semantic = fact_dedupe_key(entry, include_sources=False)
    if not any(fact_dedupe_key(e, include_sources=False) == semantic for e in bucket):
        bucket.append(entry)
    for s in entry.sources or []:
        if s and s not in block.sources:
            block.sources.append(s)
    block.sources = sort_sources_by_priority(block.sources)


def _collect_all_facts(
    domain_views: List[DomainKnowledge],
    merged_advantages: List[LegalFactEntry],
    regulatory_obligations: List[LegalFactEntry],
) -> List[Tuple[LegalFactEntry, str]]:
    items: List[Tuple[LegalFactEntry, str]] = []
    for view in domain_views or []:
        for entry in view.advantages or []:
            items.append((entry, "advantages"))
        for entry in view.conditions or []:
            items.append((entry, "conditions"))
        for entry in view.restrictions or []:
            items.append((entry, "limits"))
        for entry in view.loss_of_benefits or []:
            items.append((entry, "limits"))
        for entry in view.obligations or []:
            items.append((entry, "obligations"))
    for entry in merged_advantages or []:
        items.append((entry, "advantages"))
    for entry in regulatory_obligations or []:
        items.append((entry, "obligations"))
    return items


def build_article_blocks(
    domain_views: List[DomainKnowledge],
    merged_advantages: List[LegalFactEntry],
    regulatory_obligations: List[LegalFactEntry],
    articles: Optional[List[Dict[str, Any]]] = None,
) -> List[ArticleBlock]:
    buckets: Dict[str, ArticleBlock] = {}
    for entry, attr in _collect_all_facts(domain_views, merged_advantages, regulatory_obligations):
        _assign_fact(buckets, entry, attr, articles)

    blocks = [
        b for b in buckets.values()
        if b.has_content and b.article_ref.casefold() not in _INVALID_ARTICLE_REFS
    ]
    return sort_article_blocks(blocks)


def sort_article_blocks(blocks: List[ArticleBlock]) -> List[ArticleBlock]:
    """Tri juridique : Loi > Code > Décret > Arrêté > Circulaire."""
    return sorted(
        list(blocks or []),
        key=lambda b: (
            -source_priority_rank(b.article_ref or primary_source(b.sources)),
            -source_priority_rank(primary_source(b.sources)),
            b.article_ref.casefold(),
        ),
    )


def _filter_view_facts(
    entries: List[LegalFactEntry],
    *,
    strict: bool = False,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> List[LegalFactEntry]:
    from investment_engine.agents.advantage_lifecycle_trace import (
        adv_lifecycle_enabled,
        explain_relevance_rejection,
        log_filter_diff,
    )

    enriched = enrich_legal_relevance_batch(entries, articles)
    if strict:
        kept = [e for e in enriched if is_legally_relevant_fact(e, strict=True)]
        if adv_lifecycle_enabled():
            adv_before = [
                e for e in enriched if getattr(e, "fact_type", "") in ("advantage", "beneficiary")
            ]
            if adv_before:
                adv_kept = [
                    e for e in kept if getattr(e, "fact_type", "") in ("advantage", "beneficiary")
                ]
                log_filter_diff(
                    fonction="_filter_view_facts(strict=True)",
                    before=adv_before,
                    after=adv_kept,
                    reason_fn=lambda e: explain_relevance_rejection(e, strict=True),
                )
        return merge_similar_advantages(kept)
    kept = [e for e in enriched if is_legally_relevant_fact(e, strict=False)]
    if adv_lifecycle_enabled():
        adv_before = [
            e for e in enriched if getattr(e, "fact_type", "") in ("advantage", "beneficiary")
        ]
        if adv_before:
            adv_kept = [
                e for e in kept if getattr(e, "fact_type", "") in ("advantage", "beneficiary")
            ]
            log_filter_diff(
                fonction="_filter_view_facts(strict=False)",
                before=adv_before,
                after=adv_kept,
                reason_fn=lambda e: explain_relevance_rejection(e, strict=False),
            )
    return dedupe_fact_list(kept)


def finalize_knowledge_for_render(
    *,
    domain_views: List[DomainKnowledge],
    merged_advantages: List[LegalFactEntry],
    regulatory_obligations: List[LegalFactEntry],
    recommendations: List[str],
    articles: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[DomainKnowledge], List[LegalFactEntry], List[LegalFactEntry], List[str], List[ArticleBlock], List[AdvantageTier]]:
    """Déduplication finale + filtrage qualité juridique + blocs article."""
    finalized_views: List[DomainKnowledge] = []
    for view in domain_views or []:
        finalized_views.append(
            DomainKnowledge(
                domain=view.domain,
                title=view.title,
                advantages=_filter_view_facts(view.advantages, strict=True, articles=articles),
                obligations=_filter_view_facts(view.obligations, articles=articles),
                conditions=_filter_view_facts(view.conditions, articles=articles),
                restrictions=_filter_view_facts(view.restrictions, articles=articles),
                loss_of_benefits=_filter_view_facts(view.loss_of_benefits, articles=articles),
                sanctions=_filter_view_facts(view.sanctions, articles=articles),
                beneficiaries=_filter_view_facts(view.beneficiaries, articles=articles),
                queried=view.queried,
            )
        )

    transversal = _filter_view_facts(merged_advantages or [], strict=True, articles=articles)
    regulatory = _filter_view_facts(regulatory_obligations or [], articles=articles)
    recs = dedupe_string_list(recommendations or [])

    blocks = filter_article_blocks(
        build_article_blocks(finalized_views, transversal, regulatory, articles)
    )

    all_advantages: List[LegalFactEntry] = []
    for view in finalized_views:
        all_advantages.extend(view.advantages or [])
    all_advantages.extend(transversal)
    tiers = build_advantage_tiers(all_advantages)

    return finalized_views, transversal, regulatory, recs, blocks, tiers


# ---------------------------------------------------------------------------
# Hiérarchisation des avantages
# ---------------------------------------------------------------------------

_TIER_SPEC: Dict[str, Tuple[str, str]] = {
    "principal": ("PRINCIPAL", "⭐⭐⭐"),
    "secondary": ("SECONDARY", "⭐⭐"),
    "complementary": ("COMPLEMENTARY", "⭐"),
    "low": ("COMPLEMENTARY", "⭐"),
}


def tier_stars(tier: str) -> str:
    return _TIER_SPEC.get(tier, ("", ""))[1]


def advantage_relevance_tier(entry: LegalFactEntry) -> str:
    if not entry or not entry.text or is_generic_fact(entry):
        return "low"
    n_sources = len(entry.sources or [])
    relevance = entry.legal_relevance_score or compute_legal_relevance_score(entry)
    composite = (
        relevance * 0.40
        + (entry.score or 0) * 0.20
        + (entry.question_score or 0) * 0.15
        + (entry.importance or 0) * 0.15
        + min(n_sources / 3.0, 1.0) * 0.10
    )
    if entry.question_match and composite >= 0.72 and n_sources >= 1:
        return "principal"
    if entry.legal_specificity == LegalSpecificity.HIGH and composite >= 0.60 and n_sources >= 1:
        return "principal"
    if entry.question_match and composite >= 0.52:
        return "secondary"
    if composite >= MIN_LEGAL_RELEVANCE_SCORE:
        return "complementary"
    return "low"


def build_advantage_tiers(entries: Iterable[LegalFactEntry]) -> List[AdvantageTier]:
    buckets: Dict[str, List[LegalFactEntry]] = {k: [] for k in _TIER_SPEC}
    for entry in entries or []:
        if not entry or entry.fact_type not in ("advantage", "beneficiary"):
            continue
        if getattr(entry, "applicability_status", APPLICABLE) != APPLICABLE:
            continue
        tier = advantage_relevance_tier(entry)
        buckets[tier].append(entry)
    out: List[AdvantageTier] = []
    for key in ("principal", "secondary", "complementary", "low"):
        group = sorted(
            buckets.get(key) or [],
            key=lambda e: (e.legal_relevance_score or e.score, e.importance),
            reverse=True,
        )
        if not group:
            continue
        label, stars = _TIER_SPEC[key]
        if key == "low" and not any(is_presentable_fact(e) for e in group):
            continue
        out.append(AdvantageTier(tier=key, label=label, stars=stars, entries=group))
    return out


# ---------------------------------------------------------------------------
# Score de confiance juridique
# ---------------------------------------------------------------------------

def _avg_rerank_score(articles: List[Dict[str, Any]]) -> float:
    scores = [
        float(a.get("rerank_score"))
        for a in (articles or [])
        if a.get("rerank_score") is not None
    ]
    if not scores:
        return 0.5
    return max(0.0, min(1.0, sum(scores) / len(scores)))


def compute_legal_confidence(
    *,
    merged: MergedResult,
    domain_views: List[DomainKnowledge],
    article_blocks: List[ArticleBlock],
    conflicts: List[Conflict],
    legal_conflicts: List[LegalConflictDetail],
    has_exploitable: bool,
) -> LegalConfidence:
    articles = merged.articles or []
    sources = sort_sources_by_priority(merged.sources or [])
    rerank_avg = _avg_rerank_score(articles)
    n_sources = len(sources)
    domains_covered = sum(1 for v in domain_views if v.has_content)
    n_domains = max(1, len(merged.domains or []))
    domain_ratio = domains_covered / n_domains
    fusion_ratio = min(1.0, len(article_blocks) / max(1, n_sources))
    conflict_n = len(conflicts) + len(legal_conflicts)
    presentable = sum(
        1 for v in domain_views for a in (v.advantages or []) if is_presentable_fact(a)
    )
    presentable_ratio = min(1.0, presentable / max(1, sum(len(v.advantages or []) for v in domain_views)))

    raw = (
        rerank_avg * 0.28
        + min(n_sources / 5.0, 1.0) * 0.18
        + domain_ratio * 0.18
        + fusion_ratio * 0.12
        + presentable_ratio * 0.14
        + (0.1 if has_exploitable else 0.0)
        - conflict_n * 0.08
    )
    raw = max(0.0, min(1.0, raw))

    if raw >= 0.82:
        level = "Très élevé"
        summary = (
            "Les textes consultés convergent et couvrent les domaines visés "
            "avec une traçabilité solide."
        )
    elif raw >= 0.65:
        level = "Élevé"
        summary = "La réponse repose sur plusieurs sources cohérentes et vérifiables."
    elif raw >= 0.45:
        level = "Moyen"
        summary = (
            "Les éléments retrouvés sont exploitables mais certains points "
            "méritent une vérification complémentaire."
        )
    else:
        level = "Faible"
        summary = (
            "La couverture documentaire est partielle ; l'applicabilité concrète "
            "reste à confirmer."
        )

    return LegalConfidence(
        level=level,
        score=round(raw, 3),
        summary=summary,
        factors={
            "rerank_avg": round(rerank_avg, 3),
            "sources_count": n_sources,
            "domains_covered": domains_covered,
            "article_blocks": len(article_blocks),
            "conflicts": conflict_n,
            "presentable_advantages": presentable,
        },
    )


# ---------------------------------------------------------------------------
# Conditions du cumul
# ---------------------------------------------------------------------------

_CUMUL_STATUS_ICON = {
    "compatible": "✔ compatible",
    "conditional": "✔ compatible sous conditions",
    "verify": "⚠ nécessite une vérification",
    "incompatible": "✘ incompatible",
}


def _is_cumul_question(question: str) -> bool:
    try:
        from knowledge.cumulative_benefits import is_cumulative_benefits_question
        if is_cumulative_benefits_question(question):
            return True
    except ImportError:
        pass
    q = (question or "").casefold()
    return bool(re.search(r"cumul|cumuler|compatible|plusieurs\s+r[ée]gimes|peut\s+b[ée]n[ée]ficier", q))


def _synthesize_cumul_eligibility(
    question: str,
    domain_views: List[DomainKnowledge],
    project: Optional[Any],
    all_sources: List[str],
) -> List[str]:
    """Conditions d'éligibilité issues uniquement des faits présents."""
    items: List[str] = []
    seen: Set[str] = set()

    def _add(text: str) -> None:
        clean = (text or "").strip().rstrip(".")
        key = _normalize(clean)
        if not key or key in seen:
            return
        seen.add(key)
        items.append(clean)

    if project:
        for trait in project.traits or []:
            tl = trait.casefold()
            if "export" in tl:
                _add("Statut d'entreprise totalement exportatrice")
            if "développement régional" in tl or "zdr" in tl:
                _add("Implantation en zone de développement régional")

    for view in domain_views or []:
        for entry in (view.conditions or []) + (view.advantages or []):
            for cond in (entry.conditions or []):
                _add(cond)
            if entry.fact_type == "condition":
                _add(entry.label or entry.text)

    for src in all_sources or []:
        sl = src.casefold()
        if "2017-389" in sl or "2017_389" in sl:
            _add("Respect des dispositions du décret n°2017-389")
        if "2016-71" in sl or "2016_71" in sl:
            _add("Respect des dispositions de la loi n°2016-71")
        if "code des changes" in sl:
            _add("Respect des obligations du code des changes")

    q = question.casefold()
    if "export" in q and not any("export" in _normalize(i) for i in items):
        pass  # ne pas inventer
    return items[:8]


def build_cumul_conditions(
    question: str,
    domains: List[str],
    domain_views: List[DomainKnowledge],
    cross_links: List[Any],
    conflicts: List[Conflict],
    legal_conflicts: List[LegalConflictDetail],
    *,
    project: Optional[Any] = None,
    all_sources: Optional[List[str]] = None,
) -> List[CumulCondition]:
    if not _is_cumul_question(question) and len(domains or []) < 2:
        return []

    eligibility = _synthesize_cumul_eligibility(
        question, domain_views, project, list(all_sources or []),
    )
    eligibility_text = ""
    if eligibility:
        eligibility_text = "Conditions d'éligibilité :\n" + "\n".join(
            f"- {e}" for e in eligibility
        )

    view_map = {v.domain: v for v in domain_views or []}
    items: List[CumulCondition] = []
    pairs = [
        ("finance", "investment", "Avantages fiscaux (LF) et primes d'investissement"),
        ("finance", "exchange", "Avantages fiscaux et obligations de change"),
        ("investment", "exchange", "Primes d'investissement et obligations de change"),
    ]
    for src, tgt, label in pairs:
        if src not in domains or tgt not in domains:
            continue
        v_src = view_map.get(src)
        v_tgt = view_map.get(tgt)
        has_src = bool(v_src and v_src.has_content)
        has_tgt = bool(v_tgt and v_tgt.has_content)
        sources = sort_sources_by_priority(
            [s for v in (v_src, v_tgt) if v for a in (v.advantages or []) for s in (a.sources or [])]
        )
        if not has_src or not has_tgt:
            status = "verify"
            desc = "Un des corpus consultés ne fournit pas de fait exploitable distinct."
        elif conflicts or legal_conflicts:
            status = "verify"
            desc = "Des divergences entre textes ont été signalées — vérification recommandée."
        elif cross_links or eligibility:
            status = "conditional"
            desc = (
                "Le cumul est envisageable lorsque les conditions propres "
                "à chaque texte sont respectées."
            )
        else:
            status = "compatible"
            desc = "Les extraits consultés ne signalent pas d'incompatibilité manifeste."
        if eligibility_text:
            desc = f"{desc}\n\n{eligibility_text}"
        items.append(
            CumulCondition(
                status=status,
                label=label,
                description=desc,
                domains=[src, tgt],
                sources=sources[:4],
            )
        )
    return items


# ---------------------------------------------------------------------------
# Conflits juridiques
# ---------------------------------------------------------------------------

_PRIME_PCT_RE = re.compile(r"(\d+)\s*%", re.I)


def detect_legal_conflicts(
    domain_views: List[DomainKnowledge],
    merged_conflicts: List[str],
) -> List[LegalConflictDetail]:
    details: List[LegalConflictDetail] = []
    seen: Set[str] = set()

    for note in merged_conflicts or []:
        key = note.casefold()
        if key in seen:
            continue
        seen.add(key)
        details.append(
            LegalConflictDetail(
                text_a=note,
                text_b="",
                conflict_nature="divergence_inter_corpus",
                domains=[],
            )
        )

    by_domain: Dict[str, List[Tuple[str, str, List[str]]]] = {}
    for view in domain_views or []:
        for entry in view.advantages or []:
            text = entry.label or entry.text or ""
            if not re.search(r"prime", text, re.I):
                continue
            match = _PRIME_PCT_RE.search(text)
            if not match:
                continue
            by_domain.setdefault(view.domain, []).append(
                (match.group(1), text, list(entry.sources or []))
            )

    if len(by_domain) >= 2:
        domain_list = list(by_domain.keys())
        for i, d_a in enumerate(domain_list):
            for d_b in domain_list[i + 1:]:
                pcts_a = {p for p, _, _ in by_domain[d_a]}
                pcts_b = {p for p, _, _ in by_domain[d_b]}
                if pcts_a and pcts_b and pcts_a != pcts_b:
                    text_a = by_domain[d_a][0][1]
                    text_b = by_domain[d_b][0][1]
                    key = f"{text_a}|{text_b}"
                    if key in seen:
                        continue
                    seen.add(key)
                    details.append(
                        LegalConflictDetail(
                            text_a=text_a,
                            text_b=text_b,
                            conflict_nature="taux_ou_montant_de_prime_divergent",
                            sources_a=by_domain[d_a][0][2],
                            sources_b=by_domain[d_b][0][2],
                            domains=[d_a, d_b],
                        )
                    )
    return details


def build_short_answer(
    question: str,
    domains: List[str],
    legal_confidence: Optional[LegalConfidence],
    presentable_count: int,
    project: Optional[Any] = None,
) -> List[str]:
    if _is_cumul_question(question) and presentable_count > 0 and len(domains or []) >= 2:
        traits = [t.casefold() for t in (project.traits if project else [])]
        has_export = any("export" in t for t in traits)
        has_zdr = any("développement régional" in t or "zdr" in t for t in traits)
        if has_export and has_zdr:
            narrative = (
                "Oui.\n\n"
                "Une entreprise totalement exportatrice implantée en zone de développement "
                "régional peut cumuler les avantages prévus par la loi sur l'investissement "
                "avec certains avantages fiscaux des lois de finances lorsque les conditions "
                "propres à chaque texte sont respectées."
            )
        else:
            narrative = (
                "Oui.\n\n"
                "Le cumul est juridiquement possible lorsque les conditions propres "
                "à chaque texte sont respectées."
            )
        lines = [narrative]
        if legal_confidence:
            lines.append(f"\n*Confiance juridique : {legal_confidence.level}.*")
        return lines

    if presentable_count > 0 and len(domains or []) >= 2:
        lines = [
            "Plusieurs régimes juridiques peuvent s'appliquer à votre situation.",
            "Leur cumul dépend des conditions propres à chaque texte.",
        ]
    elif presentable_count > 0:
        lines = ["Les textes consultés permettent d'identifier des dispositions applicables."]
    else:
        lines = [
            "Les extraits consultés fournissent un cadre juridique partiel ; "
            "l'applicabilité concrète reste à confirmer."
        ]
    if legal_confidence:
        lines.append(f"*Confiance juridique : {legal_confidence.level}.*")
    return lines[:4]


# ---------------------------------------------------------------------------
# Conditions unifiées et obligations annexes
# ---------------------------------------------------------------------------

def collect_unified_conditions(
    domain_views: List[DomainKnowledge],
    cumul_conditions: List[CumulCondition],
    merged_advantages: List[LegalFactEntry],
) -> List[str]:
    """Fusionne conditions de cumul, éligibilité et conditions des avantages."""
    seen: Set[str] = set()
    out: List[str] = []

    def _add(text: str) -> None:
        clean = (text or "").strip().rstrip(".")
        key = _normalize(clean)
        if not key or key.startswith("le bénéfice"):
            return
        for existing in out:
            ex_key = _normalize(existing)
            if key == ex_key:
                return
            if "developpement regional" in key and "developpement regional" in ex_key:
                return
            if "exportatrice" in key and "exportatrice" in ex_key:
                return
        seen.add(key)
        out.append(clean)

    for item in cumul_conditions or []:
        for line in (item.description or "").splitlines():
            stripped = line.strip()
            if stripped.startswith("- "):
                _add(stripped[2:])
            elif stripped.startswith("• "):
                _add(stripped[2:])

    for view in domain_views or []:
        for entry in view.conditions or []:
            if not (view.advantages or []):
                continue
            _add(entry.label or entry.text)
        for entry in (view.advantages or []) + (merged_advantages or []):
            for cond in entry.conditions or []:
                _add(cond)

    return out[:12]


def _is_exchange_obligation(entry: LegalFactEntry) -> bool:
    if not entry:
        return False
    text = " ".join(
        part for part in (entry.label, entry.description, entry.text, entry.nature) if part
    )
    if "exchange" in (entry.domains or []):
        return entry.fact_type in ("obligation", "procedure", "restriction")
    inferred = infer_content_domain(text, fact_type=entry.fact_type or "obligation")
    if inferred == "exchange" and entry.fact_type in ("obligation", "procedure", "restriction"):
        return True
    return bool(_EXCHANGE_CONTENT_RE.search(text)) and entry.fact_type in (
        "obligation", "procedure", "restriction",
    )


def is_ancillary_obligation(entry: LegalFactEntry, question: str) -> bool:
    """Obligations à reléguer hors du cœur de la réponse (ex. change sur question cumul)."""
    if not entry or not entry.text:
        return True
    q = question or ""
    q_cf = q.casefold()
    q_score = entry.question_score if entry.question_score is not None else 0.0

    if _is_exchange_obligation(entry):
        if re.search(
            r"code\s+des\s+changes|obligations?\s+(?:du\s+)?code|"
            r"mes\s+propres\s+devises|\bdevise|rapatriement|domiciliation|transfert",
            q_cf,
        ):
            return False
        if _is_cumul_question(q) and not re.search(
            r"change|domiciliation|devise|rapatriement", q_cf,
        ):
            return True
        if q_score < 0.45 and not entry.question_match:
            return True
        if _is_cumul_question(q) and q_score < 0.5:
            return True

    if q_score < 0.25 and not entry.question_match:
        return True
    return False


def split_obligations_by_relevance(
    question: str,
    entries: Iterable[LegalFactEntry],
) -> Tuple[List[LegalFactEntry], List[LegalFactEntry]]:
    """Sépare obligations centrales et obligations annexes (ex. code des changes)."""
    core: List[LegalFactEntry] = []
    ancillary: List[LegalFactEntry] = []
    for entry in dedupe_fact_list(entries):
        if is_ancillary_obligation(entry, question):
            ancillary.append(entry)
        else:
            core.append(entry)
    return core, ancillary


def build_consultation_conclusion(
    question: str,
    domains: List[str],
    project: Optional[Any],
    domain_views: List[DomainKnowledge],
    ancillary_obligations: List[LegalFactEntry],
) -> List[str]:
    """Synthèse rédactionnelle — pas une répétition des faits."""
    lines: List[str] = []
    traits = [t.casefold() for t in (project.traits if project else [])]

    if _is_cumul_question(question) and len(domains or []) >= 2:
        lines.append("Le cumul est juridiquement possible.")
        lines.append("Le bénéfice effectif dépend principalement :")
        deps: List[str] = []
        if any("export" in t for t in traits):
            deps.append("du statut exportateur")
        if any("développement régional" in t or "zdr" in t for t in traits):
            deps.append("de l'implantation en ZDR")
        if "investment" in (domains or []):
            deps.append("du respect des conditions prévues par la loi n°2016-71")
        if "finance" in (domains or []):
            deps.append("du respect des dispositions fiscales applicables")
        if not deps:
            deps.append("du respect des conditions propres à chaque texte")
        for dep in deps[:5]:
            lines.append(f"- {dep},")
        if lines and lines[-1].endswith(","):
            lines[-1] = lines[-1][:-1] + "."
        if ancillary_obligations:
            lines.append(
                "Les obligations du code des changes restent applicables "
                "indépendamment du régime d'incitation."
            )
        return lines

    presentable = any(
        filter_presentable_facts(v.advantages) for v in (domain_views or [])
    )
    if len(domains or []) >= 2 and presentable:
        lines.append(
            "En conclusion, votre projet est susceptible de bénéficier de plusieurs "
            "régimes d'incitation juridique, sous réserve du respect des conditions "
            "propres à chaque texte."
        )
    elif presentable:
        lines.append(
            "En conclusion, les textes consultés permettent d'identifier un cadre "
            "juridique applicable à votre question."
        )
    else:
        lines.append(
            "En conclusion, les textes consultés fournissent un cadre juridique partiel ; "
            "l'applicabilité concrète des dispositifs reste à confirmer."
        )
    return lines


# ---------------------------------------------------------------------------
# Moteur de raisonnement juridique (Phase 6)
# ---------------------------------------------------------------------------

_DOMAIN_LABELS_REASONING = {
    "finance": "lois de finances",
    "investment": "loi sur l'investissement",
    "exchange": "code des changes",
}


def explain_exclusion(entry: LegalFactEntry, question: str) -> List[str]:
    """Justifie le rejet d'un avantage."""
    reasons: List[str] = []
    if is_generic_fact(entry):
        reasons.append("libellé trop générique, sans objet juridique précis")
    if not entry.question_match:
        reasons.append("non lié à la question posée")
    if entry.legal_specificity == LegalSpecificity.LOW:
        reasons.append("précision juridique insuffisante")
    relevance = entry.legal_relevance_score or compute_legal_relevance_score(entry)
    if relevance < MIN_LEGAL_RELEVANCE_SCORE:
        reasons.append("score de pertinence juridique insuffisant")
    if not entry.sources:
        reasons.append("sources ou conditions absentes dans les extraits consultés")
    q_cf = (question or "").casefold()
    label_cf = (entry.label or entry.text or "").casefold()
    if "investment" in (entry.domains or []) and re.search(r"\btva\b", q_cf) and "tva" not in label_cf:
        reasons.append("domaine différent de la question (fiscalité / TVA)")
    if "finance" in (entry.domains or []) and re.search(r"\bprime\b|zdr", q_cf) and "prime" not in label_cf:
        if not entry.question_match:
            reasons.append("dispositif d'investissement non directement visé par la question")
    return reasons or ["non retenu au regard des critères de pertinence juridique"]


def collect_excluded_advantages(
    pre_views: List[DomainKnowledge],
    post_views: List[DomainKnowledge],
    raw_transversal: List[LegalFactEntry],
    filtered_transversal: List[LegalFactEntry],
    question: str,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> List[ExclusionReasoning]:
    """Avantages écartés avec justification."""
    retained: Set[Tuple[str, ...]] = set()
    for view in post_views or []:
        for entry in view.advantages or []:
            retained.add(fact_dedupe_key(entry, include_sources=False))
    for entry in filtered_transversal or []:
        retained.add(fact_dedupe_key(entry, include_sources=False))

    exclusions: List[ExclusionReasoning] = []
    seen: Set[Tuple[str, ...]] = set()

    def _consider(entry: LegalFactEntry) -> None:
        if not entry or entry.fact_type not in ("advantage", "beneficiary"):
            return
        enriched = enrich_legal_relevance(entry, articles)
        key = fact_dedupe_key(enriched, include_sources=False)
        if key in retained or key in seen:
            return
        seen.add(key)
        label = (enriched.label or enriched.text or "").strip()
        if " : " in label:
            label = label.split(" : ", 1)[0].strip()
        exclusions.append(
            ExclusionReasoning(
                advantage_label=label,
                reasons=explain_exclusion(enriched, question),
            )
        )

    for view in pre_views or []:
        for entry in view.advantages or []:
            _consider(entry)
    for entry in raw_transversal or []:
        _consider(entry)
    return exclusions[:8]


def build_advantage_applicability(
    entry: LegalFactEntry,
    project: Optional[Any],
    unified_conditions: List[str],
    question: str,
    legal_case: Optional[LegalCase] = None,
) -> AdvantageApplicability:
    """Justification structurée — APPLICABLE strict, sans réserve."""
    label = (entry.label or entry.text or "").strip().rstrip(".")
    if " : " in label:
        label = label.split(" : ", 1)[0].strip()

    case = legal_case or build_legal_case(question, project)
    build_shared_narratives(case)

    result = evaluate_entry_applicability(entry, question, project, legal_case=case)

    if result.status != APPLICABLE:
        return AdvantageApplicability(
            advantage_label=label,
            applicable_because=[result.reason] if result.reason else [],
            evidence=[],
            status=result.status,
        )

    reasons = build_applicable_explanation(
        label,
        case,
        matched_beneficiaries=result.matched_beneficiaries,
        sources=list(entry.sources or [])[:3],
    )

    evidence = [
        LegalEvidence(
            citation=src,
            supports=label,
            domain=(entry.domains or ["other"])[0],
        )
        for src in (entry.sources or [])[:4]
    ]
    return AdvantageApplicability(
        advantage_label=label,
        applicable_because=reasons,
        evidence=evidence,
        status=APPLICABLE,
        legal_conditions=list(entry.conditions or [])[:4],
    )


def build_reserved_advantages(
    entries: Iterable[LegalFactEntry],
    question: str,
    project: Optional[Any] = None,
    legal_case: Optional[LegalCase] = None,
) -> List[ReservedAdvantage]:
    """Avantages dont le contexte principal est établi mais avec réserves administratives."""
    out: List[ReservedAdvantage] = []
    seen: Set[str] = set()
    case = legal_case or build_legal_case(question, project)
    build_shared_narratives(case)

    for entry in entries or []:
        if not entry or entry.fact_type not in ("advantage", "beneficiary"):
            continue
        result = evaluate_entry_applicability(entry, question, project, legal_case=case)
        if result.status != APPLICABLE_SOUS_RESERVE:
            continue
        label = (entry.label or entry.text or "").strip().rstrip(".")
        if " : " in label:
            label = label.split(" : ", 1)[0].strip()
        key = label.casefold()
        if not label or key in seen:
            continue
        seen.add(key)
        summary, detail_lines = build_reserved_explanation(
            case,
            list(result.administrative_conditions),
            matched_beneficiaries=result.matched_beneficiaries,
            advantage_label=label,
            sources=list(entry.sources or [])[:3],
        )
        out.append(
            ReservedAdvantage(
                advantage_label=label,
                reason=summary,
                established_facts=detail_lines or build_established_facts(case),
                administrative_conditions=list(result.administrative_conditions),
                sources=list(entry.sources or [])[:3],
            )
        )
    return out[:8]


def build_conditional_advantages(
    entries: Iterable[LegalFactEntry],
    question: str,
    project: Optional[Any] = None,
    legal_case: Optional[LegalCase] = None,
) -> List[ConditionalAdvantage]:
    """Avantages identifiés mais non confirmés (conditions obligatoires manquantes)."""
    out: List[ConditionalAdvantage] = []
    seen: Set[str] = set()
    case = legal_case or build_legal_case(question, project)

    for entry in entries or []:
        if not entry or entry.fact_type not in ("advantage", "beneficiary"):
            continue
        result = evaluate_entry_applicability(entry, question, project, legal_case=case)
        if result.status != CONDITIONNEL:
            continue
        label = (entry.label or entry.text or "").strip().rstrip(".")
        if " : " in label:
            label = label.split(" : ", 1)[0].strip()
        key = label.casefold()
        if not label or key in seen:
            continue
        seen.add(key)
        out.append(
            ConditionalAdvantage(
                advantage_label=label,
                reason=result.reason,
                unsatisfied_conditions=list(result.unsatisfied_conditions),
                sources=list(entry.sources or [])[:3],
            )
        )
    return out[:8]


def build_non_applicable_advantages(
    entries: Iterable[LegalFactEntry],
    question: str,
    project: Optional[Any] = None,
) -> List[ConditionalAdvantage]:
    """Avantages dont le bénéficiaire est incompatible avec le profil utilisateur."""
    out: List[ConditionalAdvantage] = []
    seen: Set[str] = set()
    intent = extract_legal_intent(question, project)

    for entry in entries or []:
        if not entry or entry.fact_type not in ("advantage", "beneficiary"):
            continue
        result = evaluate_entry_applicability(entry, question, project, legal_intent=intent)
        if result.status != NON_APPLICABLE:
            continue
        label = (entry.label or entry.text or "").strip().rstrip(".")
        if " : " in label:
            label = label.split(" : ", 1)[0].strip()
        key = label.casefold()
        if not label or key in seen:
            continue
        seen.add(key)
        out.append(
            ConditionalAdvantage(
                advantage_label=label,
                reason=result.reason,
                unsatisfied_conditions=list(result.unsatisfied_conditions),
                sources=list(entry.sources or [])[:3],
            )
        )
    return out[:8]


def build_cumul_analysis(
    question: str,
    domains: List[str],
    cumul_conditions: List[CumulCondition],
    legal_conflicts: List[LegalConflictDetail],
    cross_links: List[Any],
    sources: List[str],
) -> Optional[CumulAnalysis]:
    """Analyse argumentée du cumul — pas un simple « cumul possible »."""
    if not _is_cumul_question(question) or len(domains or []) < 2:
        return None

    reasoning = [
        "Le cumul est juridiquement envisageable car :",
        "- les avantages proviennent de textes différents ;",
    ]
    if legal_conflicts:
        reasoning.append(
            "- certains points appellent toutefois une vérification approfondie ;"
        )
    else:
        reasoning.append(
            "- aucun texte identifié ne prévoit une exclusion expresse ;"
        )
    reasoning.append(
        "- les conditions d'éligibilité propres à chaque texte restent indépendantes."
    )

    if cross_links:
        for link in cross_links[:1]:
            if link.description and "change" not in link.description.casefold()[:30]:
                reasoning.append(
                    f"- {link.description.rstrip('.')}."
                )

    evidence = [
        LegalEvidence(citation=src, supports="compatibilité des régimes")
        for src in (sources or [])[:6]
    ]
    return CumulAnalysis(
        summary=(
            "Au regard des textes consultés, le cumul des régimes identifiés "
            "apparaît juridiquement envisageable sous réserve du respect des "
            "conditions propres à chaque corpus."
        ),
        reasoning=reasoning,
        evidence=evidence,
    )


def build_legal_risks(
    domain_views: List[DomainKnowledge],
    ancillary_obligations: List[LegalFactEntry],
    legal_conflicts: List[LegalConflictDetail],
) -> List[LegalRisk]:
    """Analyse des risques juridiques."""
    risks: List[LegalRisk] = []
    for view in domain_views or []:
        for entry in view.loss_of_benefits or []:
            label = (entry.label or entry.text or "").strip().rstrip(".")
            if label:
                risks.append(
                    LegalRisk(
                        description=f"Perte des avantages en cas de : {label.lower()}.",
                        category="cessation",
                    )
                )
    if ancillary_obligations:
        risks.append(
            LegalRisk(
                description=(
                    "Les obligations du code des changes demeurent applicables "
                    "indépendamment des régimes d'incitation."
                ),
                category="exchange",
            )
        )
    if legal_conflicts:
        risks.append(
            LegalRisk(
                description=(
                    "Un contrôle approfondi de l'administration peut être nécessaire "
                    "en raison de divergences entre textes."
                ),
                category="administration",
            )
        )
    if not any(r.category == "administration" for r in risks):
        risks.append(
            LegalRisk(
                description=(
                    "L'effectivité des avantages reste subordonnée au respect "
                    "des conditions et à l'appréciation de l'administration."
                ),
                category="administration",
            )
        )
    return risks[:5]


def build_conflict_reasonings(
    legal_conflicts: List[LegalConflictDetail],
) -> List[ConflictReasoning]:
    """Conflits potentiels structurés avec recommandation."""
    out: List[ConflictReasoning] = []
    for conflict in legal_conflicts or []:
        if not conflict.text_a:
            continue
        text_b = conflict.text_b or "autre disposition consultée"
        nature = (conflict.conflict_nature or "divergence").replace("_", " ")
        out.append(
            ConflictReasoning(
                text_a=conflict.text_a,
                text_b=text_b,
                conflict_nature=nature,
                recommendation=(
                    "Il est recommandé de confronter les textes complets et de "
                    "vérifier la hiérarchie des normes avant toute décision."
                ),
            )
        )
    return out


def collect_legal_evidence(
    sources: List[str],
    article_blocks: List[ArticleBlock],
    advantage_applicability: List[AdvantageApplicability],
) -> List[LegalEvidence]:
    """Preuves juridiques pour le fondement de l'avis."""
    evidence: List[LegalEvidence] = []
    seen: Set[str] = set()
    for adv in advantage_applicability or []:
        for ev in adv.evidence or []:
            key = ev.citation.casefold()
            if key not in seen:
                seen.add(key)
                evidence.append(ev)
    for src in sort_sources_by_priority(sources or [])[:8]:
        key = src.casefold()
        if key in seen:
            continue
        seen.add(key)
        evidence.append(LegalEvidence(citation=src, supports="texte de référence"))
    for block in article_blocks or []:
        ref = block.article_ref
        if ref and ref.casefold() not in seen:
            seen.add(ref.casefold())
            evidence.append(LegalEvidence(citation=ref, supports="article consulté"))
    return evidence[:10]


def build_legal_opinion(
    question: str,
    reasoning: LegalReasoning,
) -> LegalOpinion:
    """Synthèse Avis juridique : Avis / Analyse / Fondement / Risques / Conclusion."""
    avis_parts: List[str] = []
    if reasoning.cumul_analysis:
        avis_parts.append(reasoning.cumul_analysis.summary)
    elif reasoning.advantage_applicability:
        labels = [a.advantage_label for a in reasoning.advantage_applicability[:3]]
        avis_parts.append(
            "Au regard des textes consultés, les dispositifs suivants paraissent "
            f"applicables à votre situation : {', '.join(labels)}."
        )
    if reasoning.conditional_advantages:
        cond_labels = [c.advantage_label for c in reasoning.conditional_advantages[:3]]
        avis_parts.append(
            "D'autres avantages existent mais nécessitent des conditions non confirmées "
            f"dans votre question : {', '.join(cond_labels)}."
        )
    if reasoning.reserved_advantages:
        res_labels = [c.advantage_label for c in reasoning.reserved_advantages[:3]]
        avis_parts.append(
            "Certains dispositifs paraissent applicables sous réserve d'une vérification "
            f"administrative : {', '.join(res_labels)}."
        )
    if not avis_parts:
        avis_parts.append(
            "Au regard des textes consultés, le cadre juridique applicable "
            "reste partiellement documenté."
        )
    if reasoning.confidence:
        avis_parts.append(f"Niveau de confiance : {reasoning.confidence}.")

    analyse: List[str] = list(reasoning.analysis or [])
    if reasoning.cumul_analysis:
        analyse.extend(reasoning.cumul_analysis.reasoning)

    fondement = collect_legal_evidence(
        reasoning.applicable_texts,
        [],
        reasoning.advantage_applicability,
    )

    risques = [r.description for r in reasoning.risks or []]

    conclusion = list(reasoning.conclusion or [])
    if not conclusion:
        conclusion = [
            "L'analyse des dispositions applicables permet d'orienter la décision, "
            "sous réserve du respect des conditions et des limites identifiées."
        ]

    return LegalOpinion(
        avis=" ".join(avis_parts),
        analyse=analyse,
        fondement=fondement,
        risques=risques,
        conclusion=conclusion,
    )


def _exchange_summary_from_reasoning(exchange: Optional[ExchangeReasoning]) -> Optional[ExchangeReasoningSummary]:
    if not exchange or not exchange.active:
        return None
    return ExchangeReasoningSummary(
        active=True,
        summary=exchange.summary,
        obligations=list(exchange.obligations),
        prohibitions=list(exchange.prohibitions),
        authorizations=list(exchange.authorizations),
        procedures=list(exchange.procedures),
        documents=list(exchange.documents),
    )


def build_legal_reasoning(
    *,
    question: str,
    domains: List[str],
    project: Optional[Any],
    domain_views: List[DomainKnowledge],
    merged_advantages: List[LegalFactEntry],
    unified_conditions: List[str],
    cumul_conditions: List[CumulCondition],
    legal_conflicts: List[LegalConflictDetail],
    legal_confidence: Optional[LegalConfidence],
    article_blocks: List[ArticleBlock],
    sources: List[str],
    cross_links: List[Any],
    ancillary_obligations: List[LegalFactEntry],
    conclusion: List[str],
    pre_views: Optional[List[DomainKnowledge]] = None,
    raw_transversal: Optional[List[LegalFactEntry]] = None,
    articles: Optional[List[Dict[str, Any]]] = None,
    regulatory_obligations: Optional[List[LegalFactEntry]] = None,
    exchange_reasoning: Optional[ExchangeReasoning] = None,
    guidance_answers: Optional[Dict[str, str]] = None,
    procedure_payloads: Optional[List[Any]] = None,
    speech_act: Optional[str] = None,
) -> LegalReasoning:
    """Construit le raisonnement juridique complet."""
    issue = question.strip() if question else "Question juridique"

    legal_case = build_legal_case(question, project)
    # Propagate explicit interview rejections into the dossier before applicability.
    if guidance_answers:
        AnswerFilter(legal_case, guidance_answers)
    build_shared_narratives(legal_case)

    applicable_texts = sort_sources_by_priority(sources or [])[:12]

    all_retained: List[LegalFactEntry] = []
    for view in domain_views or []:
        all_retained.extend(view.advantages or [])
    all_retained.extend(merged_advantages or [])

    annotate_advantages(all_retained, question, project)
    pre_filter = list(all_retained)
    all_retained = [
        e for e in all_retained
        if getattr(e, "applicability_status", APPLICABLE) == APPLICABLE
    ]
    all_retained = sorted(
        all_retained,
        key=lambda e: -(e.legal_relevance_score or e.score),
    )

    conditional_advantages = build_conditional_advantages(
        pre_filter, question, project, legal_case=legal_case,
    )
    reserved_advantages = build_reserved_advantages(
        pre_filter, question, project, legal_case=legal_case,
    )
    non_applicable_advantages = build_non_applicable_advantages(pre_filter, question, project)

    advantage_applicability = [
        build_advantage_applicability(e, project, unified_conditions, question, legal_case=legal_case)
        for e in all_retained[:8]
    ]

    case_summary = LegalCaseSummary(
        dossier_intro=build_dossier_summary(legal_case),
        shared_narratives=list(legal_case.shared_narratives),
        established_facts=build_established_facts(legal_case),
    )

    exclusions: List[ExclusionReasoning] = []
    if pre_views is not None:
        exclusions = collect_excluded_advantages(
            pre_views,
            domain_views,
            raw_transversal or [],
            merged_advantages or [],
            question,
            articles,
        )

    cumul_analysis = build_cumul_analysis(
        question, domains, cumul_conditions, legal_conflicts, cross_links, applicable_texts,
    )

    analysis: List[str] = []
    if len(domains or []) >= 2:
        analysis.append("L'analyse des dispositions applicables relève de :")
        for d in domains:
            analysis.append(f"- {_DOMAIN_LABELS_REASONING.get(d, d)}")
    if cumul_analysis:
        analysis.append(cumul_analysis.summary)

    conflicts = build_conflict_reasonings(legal_conflicts)

    confidence = legal_confidence.level if legal_confidence else "Moyen"

    if exchange_reasoning is None:
        exchange_reasoning = build_exchange_reasoning(
            question,
            domain_views,
            regulatory_obligations=regulatory_obligations or [],
            ancillary_obligations=ancillary_obligations or [],
        )

    reasoning = LegalReasoning(
        issue=issue,
        applicable_texts=applicable_texts,
        analysis=analysis,
        conditions=list(unified_conditions or []),
        limitations=[],
        conclusion=list(conclusion or []),
        confidence=confidence,
        advantage_applicability=advantage_applicability,
        conditional_advantages=conditional_advantages,
        reserved_advantages=reserved_advantages,
        non_applicable_advantages=non_applicable_advantages,
        exchange_reasoning=_exchange_summary_from_reasoning(exchange_reasoning),
        exclusions=exclusions,
        cumul_analysis=cumul_analysis,
        risks=[],
        conflicts=conflicts,
        case_summary=case_summary,
    )

    # AnswerFilter : après applicabilité, avant construction des sections / Render
    answer_filter = AnswerFilter(legal_case, guidance_answers)
    reasoning = answer_filter.filter(
        reasoning,
        ancillary_obligations=ancillary_obligations,
        legal_conflicts=legal_conflicts,
        domain_views=domain_views,
    )
    reasoning.legal_opinion = build_legal_opinion(question, reasoning)

    reasoning.legal_report = build_legal_report(
        reasoning,
        unified_conditions=list(reasoning.conditions or []),
        conclusion=list(reasoning.conclusion or []),
        source_facts=list(pre_filter),
        domain_views=list(domain_views or []),
    )
    reasoning.legal_report = answer_filter.filter_report(reasoning.legal_report)
    from investment_engine.agents.answer_filter import finalize_report_after_filter

    reasoning.legal_report = finalize_report_after_filter(
        reasoning.legal_report, reasoning
    )

    # Procédures administratives — uniquement si question procédurale (sinon None)
    # Architecture C: fact_fusion transports ProcedurePayload produced by domain agents.
    from investment_engine.agents.procedure_flow import attach_procedure_flow

    attach_procedure_flow(
        reasoning,
        question=issue,
        source_facts=list(pre_filter),
        domain_views=list(domain_views or []),
        regulatory_obligations=list(regulatory_obligations or []),
        ancillary_obligations=list(ancillary_obligations or []),
        procedure_payloads=list(procedure_payloads or []),
        speech_act=speech_act,
    )
    return reasoning
