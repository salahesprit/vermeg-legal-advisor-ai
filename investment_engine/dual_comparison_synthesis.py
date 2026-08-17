"""Synthèse comparative A vs B — tableau + résumé à partir de deux résumés finance distincts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.compact_report import LegalFacts, extract_legal_facts
from investment_engine.exchange_rule_extraction import _clean_bullet, _split_sentences
from investment_engine.finance_synthesis import _dedupe, _is_vague_bullet
from investment_engine.investment_finance_synthesis import extract_investment_finance_content
from knowledge.comparison_extraction import (
    ComparisonProjectSide,
    DualComparisonSubjects,
    detect_comparison_projects,
    refine_comparison_labels,
)
from knowledge.comparison_retrieval import (
    filter_comparison_candidates,
    filter_legal_facts_by_subject,
    is_irrelevant_comparison_chunk,
    is_relevant_comparison_sentence,
    subject_fact_relevance_score,
)


@dataclass
class ComparisonSideSummary:
    """Résumé finance/investissement pour un seul sujet de comparaison."""

    project_type: str
    label: str
    subject: str
    facts: LegalFacts
    articles_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_type": self.project_type,
            "label": self.label,
            "subject": self.subject,
            "articles_count": self.articles_count,
            "finance_summary": self.facts.to_dict(),
        }


@dataclass
class DualComparisonSummaries:
    left: ComparisonSideSummary
    right: ComparisonSideSummary

    def to_dict(self) -> Dict[str, Any]:
        return {
            "left": self.left.to_dict(),
            "right": self.right.to_dict(),
        }


def _add_unique(bucket: List[str], item: str) -> None:
    text = (item or "").strip()
    if not text:
        return
    key = text.casefold()
    if key not in {x.casefold() for x in bucket}:
        bucket.append(text)


def _prune_cross_subject_noise(facts: LegalFacts, project_type: Optional[str]) -> None:
    """Évite de mélanger ENR et tourisme dans un résumé mono-sujet."""
    if project_type == "tourism":
        facts.renewable_energy = []
    elif project_type == "photovoltaic":
        facts.advantages = [
            a for a in facts.advantages
            if not re.search(r"tourist|h[ôo]tel|h[eé]bergement", a, re.I)
        ]


def build_subject_finance_summary(
    articles: List[Dict[str, Any]],
    *,
    side: ComparisonProjectSide,
    question: str,
) -> ComparisonSideSummary:
    """Extrait un résumé finance dédié à un seul sujet (articles déjà scopés par retrieval)."""
    filtered = filter_comparison_candidates(articles, side.subject, min_keep=1)
    facts = extract_legal_facts(filtered, domain="finance", snippet_extraction=False)

    content = extract_investment_finance_content(
        filtered,
        question,
        project_type=side.project_type if side.project_type not in ("financial_incentive", "exchange_measure") else None,
    )
    for adv in content.get("fiscal_advantages") or []:
        if subject_fact_relevance_score(adv, side.subject) >= 0.60:
            _add_unique(facts.tax_benefits, adv)
    for adv in content.get("customs_advantages") or []:
        if subject_fact_relevance_score(adv, side.subject) >= 0.60:
            _add_unique(facts.tax_benefits, adv)
    for adv in content.get("financial_advantages") or []:
        if subject_fact_relevance_score(adv, side.subject) >= 0.60:
            _add_unique(facts.financial_aids, adv)
    for adv in (content.get("fiscal_advantages") or []) + (content.get("financial_advantages") or []):
        if subject_fact_relevance_score(adv, side.subject) >= 0.60:
            _add_unique(facts.advantages, adv)
    for cond in content.get("conditions") or []:
        if subject_fact_relevance_score(cond, side.subject) >= 0.60:
            _add_unique(facts.conditions, cond)
    for proc in content.get("procedures") or []:
        if subject_fact_relevance_score(proc, side.subject) >= 0.60:
            _add_unique(facts.procedures, proc)
    for restr in content.get("restrictions") or []:
        if subject_fact_relevance_score(restr, side.subject) >= 0.60:
            _add_unique(facts.limits, restr)

    # Filet KG : phrases ancrées au sujet (évite un résumé vide après filtrage strict)
    _harvest_subject_anchored_facts(facts, filtered, side.subject)

    filter_legal_facts_by_subject(facts, side.subject, min_score=0.60)
    _prune_cross_subject_noise(facts, side.project_type)

    ptype = side.project_type or "financial_incentive"
    return ComparisonSideSummary(
        project_type=ptype,
        label=side.label,
        subject=side.subject,
        facts=facts,
        articles_count=len(filtered),
    )


def _harvest_subject_anchored_facts(
    facts: LegalFacts,
    articles: List[Dict[str, Any]],
    subject: str,
    *,
    limit: int = 4,
) -> None:
    """Ajoute des faits uniquement s'ils passent is_relevant_comparison_sentence."""
    core = (
        list(facts.advantages)
        + list(facts.conditions)
        + list(facts.procedures)
        + list(facts.financial_aids)
        + list(facts.tax_benefits)
        + list(facts.limits)
    )
    if len(core) >= 2:
        return
    added = 0
    for article in articles or []:
        theme = (article.get("theme") or "").strip()
        body = (article.get("chunk_text") or article.get("full_article_text") or "").strip()
        blob = f"{theme}. {body}" if theme else body
        for sentence in _split_sentences(blob):
            if not is_relevant_comparison_sentence(sentence, subject=subject):
                continue
            if subject_fact_relevance_score(sentence, subject) < 0.60:
                continue
            cleaned = _clean_bullet(sentence, max_len=180)
            if not cleaned:
                continue
            _add_unique(facts.advantages, cleaned)
            added += 1
            if added >= limit:
                return



def build_dual_comparison_summaries(
    subjects: DualComparisonSubjects,
    articles_a: List[Dict[str, Any]],
    articles_b: List[Dict[str, Any]],
    question: str,
) -> DualComparisonSummaries:
    """Double synthèse finance — un résumé par sujet avant toute comparaison."""
    subjects = refine_comparison_labels(subjects)
    side_a, side_b = detect_comparison_projects(subjects)
    return DualComparisonSummaries(
        left=build_subject_finance_summary(articles_a, side=side_a, question=question),
        right=build_subject_finance_summary(articles_b, side=side_b, question=question),
    )


def _join_bullets(items: List[str], *, limit: int = 2) -> Optional[str]:
    cleaned = [x.strip().rstrip(".") for x in items if (x or "").strip()]
    if not cleaned:
        return None
    return ". ".join(cleaned[:limit]) + "."


def _aspect_map_from_summary(
    side: ComparisonSideSummary,
    articles: List[Dict[str, Any]],
) -> Dict[str, str]:
    """Construit la carte thématique depuis le résumé finance du sujet."""
    facts = side.facts
    aspects: Dict[str, str] = {}

    objective = _known_objective(side.subject, "")
    if objective:
        aspects["Objectif"] = objective

    conditions = _join_bullets(facts.conditions)
    if conditions:
        aspects["Conditions d'éligibilité"] = conditions

    advantages_parts = (
        list(facts.financial_aids[:2])
        + list(facts.tax_benefits[:2])
        + list(facts.advantages[:1])
    )
    advantages = _join_bullets(advantages_parts)
    if advantages:
        aspects["Avantages / montants"] = advantages

    limits = _join_bullets(facts.limits)
    if limits:
        aspects["Limites"] = limits

    if facts.renewable_energy and side.project_type == "photovoltaic":
        enr = _join_bullets(facts.renewable_energy)
        if enr and "Avantages / montants" not in aspects:
            aspects["Avantages / montants"] = enr

    source = _legal_source(articles)
    if source != "—":
        aspects["Source juridique"] = source
    elif facts.sources:
        aspects["Source juridique"] = facts.sources[0]

    return aspects


def _detail_from_summary(summary: ComparisonSideSummary, *, limit: int = 4) -> List[str]:
    """Points détaillés depuis le résumé structuré (pas depuis les chunks bruts)."""
    facts = summary.facts
    bullets: List[str] = []
    seen: set = set()

    def _push(prefix: str, items: List[str]) -> None:
        for item in items:
            line = f"{prefix} — {item.rstrip('.')}."
            key = item.casefold()
            if key in seen:
                continue
            seen.add(key)
            bullets.append(line)
            if len(bullets) >= limit:
                return

    _push("Avantages fiscaux", facts.tax_benefits)
    if len(bullets) < limit:
        _push("Aides financières", facts.financial_aids)
    if len(bullets) < limit:
        _push("Conditions", facts.conditions)
    if len(bullets) < limit:
        _push("Limites", facts.limits)
    if len(bullets) < limit and summary.project_type == "photovoltaic":
        _push("Énergies renouvelables", facts.renewable_energy)

    if not bullets and facts.sources:
        bullets.append(f"Sources — {facts.sources[0]}")
    return bullets[:limit]

_ASPECT_RULES: List[Tuple[str, re.Pattern]] = [
    ("Objectif", re.compile(r"objectif|destin[ée]e?|visant|afin de|pour les projets|d[ée]velopp", re.I)),
    ("Conditions d'éligibilité", re.compile(r"[ée]ligib|conditions?|crit[èe]res|sous r[ée]serve|implant[ée]", re.I)),
    ("Bénéficiaires", re.compile(r"b[ée]n[ée]ficiaires?|titulaires?|personnes|entreprises|projets|exportateurs?", re.I)),
    ("Avantages / montants", re.compile(r"prime|aide|subvention|avantage|taux|montant|\d+\s*%|plafond", re.I)),
    ("Limites", re.compile(r"plafond|cumul|exclu|limit[ée]|interdit|maximum", re.I)),
]

_KNOWN_OBJECTIVES: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(r"augmentation.{0,25}valeur\s+ajout[ée]|prime.{0,30}valeur\s+ajout[ée]", re.I),
        "Encourager la création de valeur ajoutée et la compétitivité des projets d'investissement.",
    ),
    (
        re.compile(r"comp[ée]titivit[ée]", re.I),
        "Renforcer la compétitivité des entreprises et projets éligibles.",
    ),
    (
        re.compile(r"d[ée]veloppement\s+r[ée]gional", re.I),
        "Soutenir l'implantation de projets dans les zones de développement régional prioritaires.",
    ),
    (
        re.compile(r"tourist|h[ôo]tel|h[eé]bergement", re.I),
        "Développer l'investissement touristique et les projets hôteliers éligibles.",
    ),
    (
        re.compile(r"photovolta|solaire|renouvelable|\benr\b", re.I),
        "Encourager les investissements en énergies renouvelables et en production solaire.",
    ),
    (
        re.compile(r"compte.{0,20}devise", re.I),
        "Permettre les opérations en devises autorisées par la réglementation des changes.",
    ),
    (
        re.compile(r"dinar\s+convertible|compte\s+convertible", re.I),
        "Permettre les opérations en dinars convertibles selon les textes BCT applicables.",
    ),
]


def _combined_text(articles: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for article in articles or []:
        theme = (article.get("theme") or "").strip()
        body = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        if theme and body:
            parts.append(f"{theme}. {body}")
        elif body:
            parts.append(body)
        elif theme:
            parts.append(theme)
    return "\n".join(parts)


def _is_usable(sentence: str) -> bool:
    s = (sentence or "").strip()
    if len(s) < 22 or len(s) > 220:
        return False
    if _is_vague_bullet(s):
        return False
    if s.count("(") != s.count(")"):
        return False
    if re.search(r"^(?:et |ou |que |des |du |de la )", s, re.I):
        return False
    return True


def _known_objective(subject: str, text: str) -> Optional[str]:
    for pattern, label in _KNOWN_OBJECTIVES:
        if pattern.search(subject or ""):
            return label
    for pattern, label in _KNOWN_OBJECTIVES:
        if pattern.search(text or ""):
            return label
    return None


def _subject_terms(subject: str) -> List[str]:
    s = (subject or "").casefold()
    terms: List[str] = []
    for chunk in re.split(r"[^\wàâäéèêëïîôùûüç]+", s):
        if len(chunk) >= 5 and chunk not in terms:
            terms.append(chunk)
    return terms


def _best_sentence(text: str, pattern: re.Pattern, *, subject: str = "") -> Optional[str]:
    subject_terms = _subject_terms(subject)
    candidates: List[Tuple[int, str]] = []
    for sentence in _split_sentences(text):
        if not pattern.search(sentence):
            continue
        if not is_relevant_comparison_sentence(sentence, subject=subject):
            continue
        if not _is_usable(sentence):
            continue
        score = len(sentence)
        norm = sentence.casefold()
        score += sum(12 for t in subject_terms if t in norm)
        if re.search(r"prime\s+de\s+d[ée]veloppement\s+r[ée]gional", subject, re.I):
            if re.search(r"d[ée]veloppement\s+r[ée]gional|zones?\s+prioritaires", sentence, re.I):
                score += 40
            if re.search(r"valeur\s+ajout[ée]", sentence, re.I):
                score -= 25
        if re.search(r"valeur\s+ajout[ée]|augmentation", subject, re.I):
            if re.search(r"valeur\s+ajout[ée]|comp[ée]titivit[ée]", sentence, re.I):
                score += 40
            if re.search(r"d[ée]veloppement\s+r[ée]gional", sentence, re.I):
                score -= 25
        candidates.append((score, _clean_bullet(sentence, max_len=160)))
    if not candidates:
        return None
    return max(candidates, key=lambda x: x[0])[1]


def _legal_source(articles: List[Dict[str, Any]]) -> str:
    for article in articles or []:
        label = (article.get("article_label") or "").strip()
        title = (article.get("title") or article.get("source_file") or "").strip()
        if label and title:
            return f"{title} — {label}"
        if label:
            return label
        if title:
            return title
    return "—"


def _extract_aspect_map(
    subject: str,
    articles: List[Dict[str, Any]],
) -> Dict[str, str]:
    text = _combined_text(articles)
    aspects: Dict[str, str] = {}

    objective = _known_objective(subject, "")
    if objective:
        aspects["Objectif"] = objective

    for aspect, pattern in _ASPECT_RULES[1:]:
        found = _best_sentence(text, pattern, subject=subject)
        if found:
            aspects[aspect] = found

    source = _legal_source(articles)
    if source != "—":
        aspects["Source juridique"] = source

    return aspects


def _detail_bullets(
    articles: List[Dict[str, Any]],
    *,
    subject: str = "",
    limit: int = 4,
) -> List[str]:
    bullets: List[str] = []
    seen: set = set()
    for article in articles or []:
        label = (article.get("article_label") or "Art.").strip()
        text = _combined_text([article])
        if is_irrelevant_comparison_chunk(text, subject=subject):
            continue
        best = _best_sentence(
            text,
            re.compile(r"prime|aide|subvention|taux|devise|convertible|objectif|[ée]ligib|valeur\s+ajout|regional", re.I),
            subject=subject,
        )
        if not best:
            theme = (article.get("theme") or "").strip()
            if theme and len(theme) >= 20:
                best = _clean_bullet(theme, max_len=150)
        if not best:
            continue
        line = f"{label} — {best}"
        key = best.casefold()
        if key not in seen:
            seen.add(key)
            bullets.append(line)
        if len(bullets) >= limit:
            break
    return bullets


def _build_summary(
    subjects: DualComparisonSubjects,
    map_a: Dict[str, str],
    map_b: Dict[str, str],
    *,
    shared_rows: Optional[List[Tuple[str, str]]] = None,
) -> str:
    parts: List[str] = []
    obj_a = map_a.get("Objectif")
    obj_b = map_b.get("Objectif")
    if obj_a and obj_b and obj_a.casefold() != obj_b.casefold():
        parts.append(
            f"Pour {subjects.label_a} : {obj_a.rstrip('.')}. "
            f"Pour {subjects.label_b} : {obj_b.rstrip('.')}."
        )
    elif obj_a and obj_b:
        parts.append(f"Les deux dispositifs visent : {obj_a.rstrip('.')}.")
    elif obj_a:
        parts.append(f"Objectif identifié pour {subjects.label_a} : {obj_a.rstrip('.')}.")
    elif obj_b:
        parts.append(f"Objectif identifié pour {subjects.label_b} : {obj_b.rstrip('.')}.")
    adv_a = map_a.get("Avantages / montants")
    adv_b = map_b.get("Avantages / montants")
    if adv_a or adv_b:
        if adv_a and not adv_b:
            parts.append(f"Seule la {subjects.label_a} est détaillée sur les avantages dans les extraits consultés.")
        elif adv_b and not adv_a:
            parts.append(f"Seule la {subjects.label_b} est détaillée sur les avantages dans les extraits consultés.")
        elif adv_a and adv_b and adv_a.casefold() != adv_b.casefold():
            parts.append("Les avantages et montants diffèrent selon le dispositif retrouvé dans les textes.")

    cond_a = map_a.get("Conditions d'éligibilité")
    cond_b = map_b.get("Conditions d'éligibilité")
    if cond_a and cond_b and cond_a.casefold() != cond_b.casefold():
        parts.append("Les conditions d'éligibilité ne sont pas les mêmes entre les deux dispositifs.")

    if not parts:
        return (
            f"Les textes consultés décrivent des dispositifs distincts pour "
            f"{subjects.label_a} et {subjects.label_b} ; voir le tableau comparatif et le détail ci-dessous."
        )
    if shared_rows:
        labels = ", ".join(aspect.lower() for aspect, _ in shared_rows[:2])
        parts.append(f"Points communs dans les extraits : {labels}.")
    return " ".join(parts)


def _format_aspect_sections(
    subjects: DualComparisonSubjects,
    map_a: Dict[str, str],
    map_b: Dict[str, str],
) -> Tuple[str, List[Tuple[str, str, str]]]:
    """Sections par aspect — une colonne par sujet, sans ligne trompeuse avec « — »."""
    aspect_order = [
        "Objectif",
        "Conditions d'éligibilité",
        "Bénéficiaires",
        "Avantages / montants",
        "Limites",
        "Source juridique",
    ]
    lines = ["**Comparaison par thème**", ""]
    pairwise: List[Tuple[str, str, str]] = []

    for aspect in aspect_order:
        va = map_a.get(aspect)
        vb = map_b.get(aspect)
        if not va and not vb:
            continue

        lines.append(f"**{aspect}**")
        lines.append("")
        if va:
            lines.append(f"*{subjects.label_a}*")
            lines.append(f"• {va}")
            lines.append("")
        if vb:
            lines.append(f"*{subjects.label_b}*")
            lines.append(f"• {vb}")
            lines.append("")

        if va and vb and va.casefold() != vb.casefold():
            pairwise.append((aspect, va, vb))

    if not any(map_a.get(a) or map_b.get(a) for a in aspect_order):
        lines.extend([
            "Les extraits filtrés ne permettent pas de comparer précisément les deux dispositifs.",
            "",
        ])

    return "\n".join(lines).strip(), pairwise


def build_dual_comparison_answer(
    subjects: DualComparisonSubjects,
    articles_a: List[Dict[str, Any]],
    articles_b: List[Dict[str, Any]],
    question: str = "",
    *,
    summaries: Optional[DualComparisonSummaries] = None,
) -> str:
    """Réponse structurée pour toute comparaison A vs B."""
    subjects = refine_comparison_labels(subjects)
    if summaries is None:
        summaries = build_dual_comparison_summaries(
            subjects, articles_a, articles_b, question,
        )

    map_a = _aspect_map_from_summary(summaries.left, articles_a)
    map_b = _aspect_map_from_summary(summaries.right, articles_b)
    bullets_a = _detail_from_summary(summaries.left)
    bullets_b = _detail_from_summary(summaries.right)

    intro = (
        f"Comparaison entre **{subjects.label_a}** et **{subjects.label_b}**, "
        f"d'après les textes juridiques consultés."
    )
    if not articles_a and not articles_b:
        intro = (
            f"Les textes indexés ne permettent pas de comparer "
            f"**{subjects.label_a}** et **{subjects.label_b}**."
        )

    sections_block, pairwise = _format_aspect_sections(subjects, map_a, map_b)

    if pairwise:
        sections_block += "\n\n**Synthèse côte à côte** (éléments présents des deux côtés)\n\n"
        sections_block += f"| Aspect | {subjects.label_a} | {subjects.label_b} |\n"
        sections_block += "| --- | --- | --- |\n"
        for aspect, va, vb in pairwise:
            sections_block += f"| {aspect} | {va} | {vb} |\n"

    parts = [
        "### Réponse",
        "",
        intro,
        "",
        sections_block,
        "",
        "**Résumé**",
        "",
        _build_summary(subjects, map_a, map_b, shared_rows=None),
        "",
    ]

    if bullets_a:
        parts.extend([f"**Détail — {subjects.label_a}**"] + [f"• {b}" for b in bullets_a] + [""])
    if bullets_b:
        parts.extend([f"**Détail — {subjects.label_b}**"] + [f"• {b}" for b in bullets_b] + [""])

    if not bullets_a and not bullets_b:
        parts.append(
            "Les extraits disponibles ne permettent pas de détailler davantage chaque dispositif "
            "sans interprétation au-delà des textes."
        )

    return "\n".join(parts).strip()


def merge_dual_comparison_sources(
    summaries: DualComparisonSummaries,
) -> LegalFacts:
    """Compatibilité — ne fusionne plus les deux côtés (utiliser comparison_summaries)."""
    return summaries.left.facts
