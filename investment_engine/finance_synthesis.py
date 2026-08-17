"""Synthèse lisible pour réponses finance / exchange (hors pipeline investissement)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.compact_report import LegalFacts
from knowledge.multi_query_retrieval import is_tre_context

Section = Tuple[str, List[str]]  # (title, bullets)


def _combined_article_text(articles: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for article in articles:
        text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        theme = (article.get("theme") or "").strip()
        if theme and text:
            parts.append(f"{theme}. {text}")
        elif theme:
            parts.append(theme)
        elif text:
            parts.append(text)
    return "\n".join(parts)


def is_tre_question(question: str) -> bool:
    return is_tre_context(question)


def _is_raw_fragment(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 8:
        return True
    if len(t) > 110:
        return True
    if "…" in t:
        return True
    if re.search(r"^(Les dispositions|publics exerçant|judiciaires|Révision|attestation)\b", t, re.I):
        return True
    if re.search(r"^\d+\)\s", t):
        return True
    if re.search(r"article\s+\d+", t, re.I) and len(t) > 55:
        return True
    if re.search(r"disposition abrogée", t, re.I):
        return True
    return False


def _dedupe(items: List[str]) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for item in items:
        key = re.sub(r"\s+", " ", item.strip().casefold())
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


_VAGUE_BULLET_RE = re.compile(
    r"(?:"
    r"dispositif applicable|"
    r"mentionn[ée]\s+dans\s+les\s+textes|"
    r"figurent\s+dans\s+les\s+textes|"
    r"pr[ée]vu\s+par\s+les\s+textes\s+consult[ée]s|"
    r"identifi[ée]\s+dans\s+les\s+textes|"
    r"avantage\s+fiscal\s*/\s*exon[ée]ration|"
    r"des\s+dispositions\s+relatives|"
    r"dispositif\s+tunisien|"
    r"disposition\s+abrog"
    r")",
    re.I,
)

# Regroupe les formulations proches — on ne garde que la plus précise par groupe.
_SEMANTIC_CLUSTERS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"exon[ée]ration|all[èe]gement\s+fiscal|avantage\s+fiscal|franchise\s+fiscale", re.I), "exoneration"),
    (re.compile(r"suspension.{0,30}TVA", re.I), "tva"),
    (re.compile(r"r[ée]gime\s+fiscal\s+pr[ée]f[ée]rentiel", re.I), "regime"),
    (re.compile(r"franchise\s+ou\s+all[èe]gement\s+douan", re.I), "douane"),
    (re.compile(r"compte.{0,20}devise", re.I), "compte_devise"),
    (re.compile(r"transfert|rapatriement", re.I), "transfert"),
    (re.compile(r"projet\s+d['']investissement\s+[ée]ligible", re.I), "projet_eligible"),
    (re.compile(r"lois\s+de\s+finances", re.I), "loi_finances"),
    (re.compile(r"modalit[ée]s.{0,20}d[ée]cret", re.I), "decret"),
    (re.compile(r"v[ée]hicule|mat[ée]riel|camion", re.I), "exclusion_materiel"),
    (re.compile(r"limites\s+pr[ée]vues", re.I), "limites"),
]

_VAGUE_CANONICAL = frozenset({
    "primes et aides",
    "dispositif de financement",
    "subvention mentionnée",
    "subvention mentionnee",
    "dispositif énergie / environnement",
    "dispositif energie / environnement",
    "énergies renouvelables visées",
    "energies renouvelables visees",
    "technologies photovoltaïques mentionnées",
    "cadre investissement",
    "cadre loi d'investissement",
    "loi d'investissement applicable",
    "dispositif développement régional",
    "dispositif developpement regional",
    "avantage fiscal / exonération",
    "exonération fiscale mentionnée",
    "abattement fiscal mentionné",
    "dispositif tunisien résident à l'étranger",
    "zone de développement",
    "plafond financier mentionné",
    "plafond financier mentionne",
    "disposition abrogée ou modifiée",
    "disposition abrogee ou modifiee",
})


def _is_vague_bullet(text: str) -> bool:
    t = (text or "").strip()
    if not t or len(t) < 12:
        return True
    return bool(_VAGUE_BULLET_RE.search(t))


def _bullet_precision_score(text: str) -> int:
    """Score de précision — plus élevé = formulation plus concrète."""
    t = text.lower()
    if _is_vague_bullet(text):
        return 0
    score = 10
    if re.search(r"équipement|tva|droits et taxes|investissement|décret|exclu|limites", t):
        score += 5
    if re.search(r"mentionn|figurent|textes consult|selon les textes applicables|dispositif applicable", t):
        score -= 8
    if len(text) > 130:
        score -= 2
    return score


def _cluster_id(text: str) -> Optional[str]:
    for pattern, cid in _SEMANTIC_CLUSTERS:
        if pattern.search(text):
            return cid
    return None


def _semantic_dedupe(bullets: List[str], *, max_items: int = 5) -> List[str]:
    """Supprime doublons sémantiques et formulations vagues."""
    best_by_cluster: Dict[str, Tuple[int, str]] = {}
    unclustered: List[Tuple[int, str]] = []

    for bullet in bullets:
        if _is_vague_bullet(bullet):
            continue
        score = _bullet_precision_score(bullet)
        if score <= 0:
            continue
        cid = _cluster_id(bullet)
        if cid:
            prev = best_by_cluster.get(cid)
            if prev is None or score > prev[0]:
                best_by_cluster[cid] = (score, bullet)
        else:
            unclustered.append((score, bullet))

    ordered: List[str] = []
    seen: set = set()
    for _score, bullet in sorted(
        list(best_by_cluster.values()) + unclustered,
        key=lambda x: -x[0],
    ):
        key = bullet.casefold()
        if key not in seen:
            seen.add(key)
            ordered.append(bullet)
    return ordered[:max_items]


def _polish_finance_sections(
    advantages: List[str],
    conditions: List[str],
    restrictions: List[str],
    *,
    tre: bool = False,
) -> Tuple[List[str], List[str], List[str]]:
    advantages = _semantic_dedupe(advantages, max_items=3 if tre else 5)
    conditions = _semantic_dedupe(conditions, max_items=4)
    restrictions = _semantic_dedupe(restrictions, max_items=3 if tre else 4)

    if tre:
        conditions = _semantic_dedupe(conditions, max_items=4)

        # Max 2 restrictions TRE (excl. camion si véhicules déjà couverts)
        has_vehicle = any(re.search(r"v[ée]hicule|mat[ée]riel", r, re.I) for r in restrictions)
        cleaned_restr: List[str] = []
        for r in restrictions:
            if has_vehicle and re.search(r"camion", r, re.I):
                continue
            cleaned_restr.append(r)
        restrictions = cleaned_restr[:2]
        if len(restrictions) == 1 and any(re.search(r"exclu", r, re.I) for r in restrictions):
            restrictions.append("Les avantages sont accordés dans les limites prévues par la réglementation.")
        restrictions = restrictions[:2]

    return advantages, conditions, restrictions


def _facts_to_bullets(facts: LegalFacts) -> Tuple[List[str], List[str], List[str]]:
    advantages: List[str] = []
    conditions: List[str] = []
    restrictions: List[str] = []

    for item in facts.advantages + facts.tax_benefits + facts.financial_aids + facts.renewable_energy:
        if _is_raw_fragment(item) or item.casefold() in _VAGUE_CANONICAL:
            continue
        human = _humanize_canonical(item)
        if human:
            advantages.append(human)

    for item in facts.conditions:
        if _is_raw_fragment(item) or item.casefold() in _VAGUE_CANONICAL:
            continue
        human = _humanize_canonical(item)
        if human:
            conditions.append(human)

    for item in (
        facts.limits + facts.withdrawal_conditions
        + facts.withdrawal_effects + facts.exceptions
    ):
        if _is_raw_fragment(item) or item.casefold() in _VAGUE_CANONICAL:
            continue
        human = _humanize_canonical(item)
        if human:
            restrictions.append(human)

    return _dedupe(advantages), _dedupe(conditions), _dedupe(restrictions)


def _synthesize_tre_sections(
    combined_text: str,
) -> Tuple[str, List[str], List[str], List[str], List[str]]:
    """Synthèse TRE scindée : avantages fiscaux vs avantages change."""
    text = combined_text or ""
    fiscal_advantages: List[str] = []
    change_advantages: List[str] = []
    conditions: List[str] = []
    restrictions: List[str] = []

    if re.search(r"transfert\s+de\s+fonds.{0,60}exon[ée]r|exon[ée]ration.{0,60}frais\s+de\s+transfert|ressortissants\s+tunisiens\s+r[ée]sidents|frais\s+de\s+transfert", text, re.I):
        fiscal_advantages.append(
            "Exonération des opérations de transfert de fonds des Tunisiens à l’étranger des frais de transfert exigibles."
        )
    if re.search(r"franchise\s+(?:totale|douani[èe]re|fiscale|partielle)|franchise\s+totale|franchise\s+partielle|motocycle|v[ée]hicule\s+automobile", text, re.I):
        fiscal_advantages.append(
            "Franchise totale ou partielle des droits et taxes sur l'importation ou l'acquisition d'un véhicule (une fois tous les 10 ans)."
        )
    if re.search(r"camion|position\s+tarifaire\s+8704|mat[ée]riels?\s+et\s+un\s+seul\s+camion|r[ée]alisation\s+de\s+projets", text, re.I):
        fiscal_advantages.append(
            "Privilège fiscal à l'importation d'équipements, matériels et camion pour la réalisation de projets (renouvelable tous les 5 ans)."
        )
    if re.search(r"suspension.{0,60}(?:TVA|taxe sur la valeur ajoutée|droit de consommation)", text, re.I):
        fiscal_advantages.append(
            "Suspension de la TVA et des taxes sur le chiffre d'affaires lors de l'acquisition locale d'équipements."
        )

    if re.search(r"rapatriement|compte.{0,20}devise|dinars?\s+convertibles?", text, re.I):
        change_advantages.append(
            "Rapatriement des fonds et tenue de comptes en devises / dinars convertibles selon les règles de change."
        )
    elif re.search(r"compte\s+(?:en\s+)?devise|compte\s+special|compte\s+sp[ée]cial", text, re.I):
        change_advantages.append(
            "Possibilité d'ouverture ou d'utilisation de comptes en devises selon les textes applicables."
        )
    elif re.search(r"transfert.{0,30}devise", text, re.I):
        change_advantages.append(
            "Possibilité d'effectuer des transferts de devises dans les conditions prévues par le Code des changes."
        )

    # Conditions
    if re.search(r"plafond|r[ée]sidence|justificatif|justifi[ée]", text, re.I):
        conditions.append("Plafond financier et justificatifs de résidence à l'étranger.")
    if re.search(r"revenu\s+net|salaire\s+minimum|smig|salaire", text, re.I):
        conditions.append("Respect des seuils de revenus nets pour certains privilèges fiscaux.")

    # Restrictions
    if re.search(r"incessibilit[ée]|cinq\s+ans|carte\s+grise|vendu\s+pendant|ne\s+doit\s+pas\s+Ǧ?être\s+vendu", text, re.I):
        restrictions.append(
            "Incessibilité : les biens ou véhicules acquis sous privilège ne doivent pas être cédés pendant une période de cinq ans (mention d’incessibilité)."
        )
    elif re.search(r"exclu.{0,50}(?:privil[èe]ge|mat[ée]riel|v[ée]hicule|camion|position tarifaire)", text, re.I):
        m = re.search(r"([^.]{0,30}exclu[^.]{10,120})", text, re.I)
        restrictions.append(
            (m.group(1).strip() if m else "").strip(" :;-")
            or "Certains biens sont exclus selon le texte consulté."
        )
    elif re.search(r"cinq ans|une fois tous|plafond|limit[ée].{0,30}(?:avantage|prime)", text, re.I):
        m = re.search(r"([^.]{0,20}(?:une fois tous|cinq ans|plafond)[^.]{5,100})", text, re.I)
        restrictions.append(
            (m.group(1).strip() if m else "").strip(" :;-")
            or "Les avantages sont accordés dans les limites prévues par la réglementation."
        )

    intro = (
        "Les Tunisiens résidant à l'étranger peuvent bénéficier de plusieurs avantages fiscaux "
        "prévus par les textes applicables."
    )
    if not fiscal_advantages and not change_advantages and not conditions:
        intro = (
            "Les textes consultés mentionnent un dispositif applicable aux Tunisiens "
            "résidant à l'étranger, sans détailler l'ensemble des avantages dans les extraits transmis."
        )

    return (
        intro,
        _dedupe(fiscal_advantages),
        _dedupe(change_advantages),
        _dedupe(conditions),
        _dedupe(restrictions),
    )


def _synthesize_tre(combined_text: str) -> Tuple[str, List[str], List[str], List[str]]:
    intro, fiscal, change, conditions, restrictions = _synthesize_tre_sections(combined_text)
    advantages = _dedupe(fiscal + change)
    return intro, advantages, conditions, restrictions


def _humanize_canonical(label: str) -> str:
    """Reformule un libellé canonique — retourne '' si trop vague."""
    mapping = {
        "dispositif tunisien résident à l'étranger": "",
        "exonération fiscale mentionnée": "",
        "franchise fiscale": "Franchise fiscale sur certains équipements importés pour le projet.",
        "abattement fiscal mentionné": "",
        "prime compétitivité": "Prime de compétitivité sous conditions d'éligibilité.",
        "prime développement régional": "Prime de développement régional sous conditions d'éligibilité.",
        "prime développement durable": "Prime de développement durable sous conditions d'éligibilité.",
        "crédit bonifié": "Accès au crédit bonifié pour les projets éligibles.",
        "conditions d'éligibilité": "Respecter les conditions d'éligibilité prévues par la loi.",
        "plafond de cinq millions de dinars": "Plafond financier de cinq millions de dinars.",
        "cumul des primes limité au tiers du coût": "Cumul des primes limité au tiers du coût du projet.",
    }
    key = label.strip().casefold()
    if key in _VAGUE_CANONICAL:
        return ""
    for k, v in mapping.items():
        if k.casefold() == key:
            return v
    if _is_vague_bullet(label) or _is_raw_fragment(label):
        return ""
    if len(label) <= 100:  # Augmenté de 80 à 100 pour accepter les canonicals plus précis
        return label[0].upper() + label[1:] + ("." if not label.endswith(".") else "")
    return ""


def _synthesize_generic(facts: LegalFacts, combined_text: str, question: str) -> Tuple[str, List[str], List[str], List[str]]:
    advantages, conditions, restrictions = _facts_to_bullets(facts)

    if re.search(r"modalit[ée]s.{0,40}d[ée]cret", combined_text, re.I):
        conditions.append("Les modalités d'application sont fixées par décret.")

    intro = "Voici ce que permettent les textes juridiques retrouvés concernant votre question."
    if re.search(r"avantage|prime|exon[ée]ration", combined_text, re.I):
        intro = "Les textes consultés prévoient certains avantages ou incitations, sous conditions."

    return intro, advantages[:5], conditions[:4], restrictions[:4]


def _render_section(title: str, bullets: List[str]) -> Optional[str]:
    if not bullets:
        return None
    lines = [f"{title} :"] + [f"• {b}" for b in bullets]
    return "\n".join(lines)


def _merge_tre_with_facts(
    intro: str,
    advantages: List[str],
    conditions: List[str],
    restrictions: List[str],
    facts: LegalFacts,
) -> Tuple[str, List[str], List[str], List[str]]:
    """Complète la synthèse TRE sans réintroduire de formulations vagues depuis les faits."""
    fa, fc, fr = _facts_to_bullets(facts)

    for item in fa:
        if item and not _is_vague_bullet(item) and _cluster_id(item) is None:
            advantages.append(item)
    for item in fc:
        if item and not _is_vague_bullet(item) and _cluster_id(item) is None:
            conditions.append(item)
    for item in fr:
        if item and not _is_vague_bullet(item) and _cluster_id(item) is None:
            restrictions.append(item)

    advantages = _dedupe(advantages)
    conditions = _dedupe(conditions)
    restrictions = _dedupe(restrictions)

    return intro, advantages, conditions, restrictions


def build_tre_general_structured_answer(
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Réponse TRE générale : fusion lois de finances + Code des changes."""
    from investment_engine.llm_context import (
        is_exchange_law_article,
        is_finance_law_article,
    )

    articles = articles or []
    finance_articles = [a for a in articles if is_finance_law_article(a)]
    exchange_articles = [a for a in articles if is_exchange_law_article(a)]

    combined_fiscal = _combined_article_text(finance_articles) if finance_articles else ""
    combined_change = _combined_article_text(exchange_articles) if exchange_articles else ""
    combined_all = _combined_article_text(articles)

    intro, fiscal_adv, change_adv, conditions, restrictions = _synthesize_tre_sections(
        "\n".join(p for p in (combined_fiscal, combined_change) if p) or combined_all,
    )

    if combined_fiscal and not fiscal_adv:
        _, fiscal_only, _, cond_f, restr_f = _synthesize_tre_sections(combined_fiscal)
        fiscal_adv = fiscal_only
        conditions = _dedupe(conditions + cond_f)
        restrictions = _dedupe(restrictions + restr_f)

    if combined_change:
        _, _, change_only, cond_c, restr_c = _synthesize_tre_sections(combined_change)
        change_adv = _dedupe(change_adv + change_only)
        conditions = _dedupe(conditions + cond_c)
        restrictions = _dedupe(restrictions + restr_c)

    _, merged_adv, merged_cond, merged_restr = _merge_tre_with_facts(
        intro, fiscal_adv + change_adv, conditions, restrictions, facts,
    )
    fiscal_adv = [
        a for a in merged_adv
        if not re.search(r"transfert|rapatri|compte.{0,15}devise", a, re.I)
    ]
    change_adv = [
        a for a in merged_adv
        if re.search(r"transfert|rapatri|compte.{0,15}devise|mati[èe]re de change", a, re.I)
    ]
    if not fiscal_adv:
        fiscal_adv = [a for a in merged_adv if a not in change_adv]
    conditions = merged_cond
    restrictions = merged_restr

    fiscal_adv, conditions, restrictions = _polish_finance_sections(
        fiscal_adv, conditions, restrictions, tre=True,
    )
    change_adv, _, _ = _polish_finance_sections(change_adv, [], [], tre=True)

    if exchange_articles:
        if not change_adv:
            change_adv = [
                "Possibilité d'effectuer des transferts de devises dans les conditions "
                "prévues par le Code des changes.",
                "Rapatriement des fonds selon les règles applicables en matière de change.",
            ]
        else:
            if not any(re.search(r"transfert", a, re.I) for a in change_adv):
                change_adv.append(
                    "Possibilité d'effectuer des transferts de devises dans les conditions "
                    "prévues par le Code des changes."
                )
            if not any(re.search(r"rapatri", a, re.I) for a in change_adv):
                change_adv.append(
                    "Rapatriement des fonds selon les règles applicables en matière de change."
                )

    if fiscal_adv and change_adv:
        conditions = [
            c for c in conditions
            if not re.search(
                r"respecter les conditions pr[ée]vues par les lois de finances\.\s*$",
                c,
                re.I,
            )
        ]
        combined_cond = (
            "Respecter les conditions prévues par les lois de finances et le Code des changes."
        )
        if not any(_cluster_id(c) == "loi_finances" for c in conditions):
            conditions.append(combined_cond)

    has_sources = bool(facts.sources or articles)
    if not fiscal_adv and not change_adv and not conditions and not has_sources:
        return (
            "### Réponse\n\n"
            "Les textes juridiques indexés ne permettent pas de répondre à cette question.\n\n"
            "Aucune disposition pertinente n'a été retrouvée dans les lois, décrets ou circulaires indexés."
        )

    parts = ["### Réponse", "", intro, ""]

    fiscal_block = _render_section("Avantages fiscaux", fiscal_adv)
    if fiscal_block:
        parts.extend([fiscal_block, ""])

    change_block = _render_section("Avantages en matière de change", change_adv)
    if change_block:
        parts.extend([change_block, ""])

    if not fiscal_adv and not change_adv and has_sources:
        parts.extend([
            "Avantages :",
            "• Les textes consultés précisent des éléments du dispositif TRE, "
            "sans couvrir l'ensemble des avantages dans les extraits transmis.",
            "",
        ])

    cond_block = _render_section("Conditions", conditions)
    if cond_block:
        parts.extend([cond_block, ""])

    restr_block = _render_section("Restrictions", restrictions)
    if restr_block:
        parts.extend([restr_block, ""])

    return "\n".join(parts).strip()


def build_resident_tunisia_general_advantages_answer(
    question: str = "",
    articles: Optional[List[Dict[str, Any]]] = None,
    facts: Optional[LegalFacts] = None,
) -> str:
    """Réponse lorsqu'on demande des avantages généraux en tant que résident en Tunisie.
    
    Note: Les sources seront ajoutées par append_references() via le mécanisme de provenance.
    Ne pas ajouter manuellement les sources ici pour respecter la règle stricte:
    FINAL_SOURCES = SOURCES_OF_USED_FACTS
    """
    parts = [
        "### Réponse",
        "",
        "Les textes juridiques indexés ne prévoient pas d'avantages généraux accordés "
        "à toute personne résidant en Tunisie du seul fait de sa nationalité ou de sa résidence.",
        "",
        "Les dispositifs retrouvés dans les lois de finances, le Code des changes et la "
        "loi sur l'investissement ciblent plutôt des **catégories précises** :",
        "",
        "• **Investisseurs** et porteurs de projets éligibles (prime, exonérations, zones…)",
        "• **Tunisiens résidant à l'étranger (TRE)** — régime distinct",
        "• **Startups** et PME innovantes",
        "• **Exportateurs** et opérateurs en devises",
        "• **Entreprises** dans certains secteurs ou zones",
        "",
        "Pour une réponse utile, précisez votre situation : type de projet, secteur, "
        "statut (investisseur, exportateur, TRE…), ou l'avantage recherché (TVA, prime, compte en devises…).",
        "",
        "Les extraits consultés ne permettent pas d'affirmer des avantages généraux "
        "liés à la simple résidence en Tunisie.",
    ]

    return "\n".join(parts).strip()


def build_finance_structured_answer(
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Réponse finance/exchange structurée — synthèse, pas fragments d'articles."""
    articles = articles or []
    combined = _combined_article_text(articles)
    from knowledge.incentive_loss_retrieval import is_incentive_loss_question

    tre = is_tre_question(question) and not is_incentive_loss_question(question)

    if tre:
        intro, advantages, conditions, restrictions = _synthesize_tre(combined)
        intro, advantages, conditions, restrictions = _merge_tre_with_facts(
            intro, advantages, conditions, restrictions, facts,
        )
    else:
        from investment_engine.investment_finance_synthesis import (
            build_general_finance_structured_answer,
            is_finance_advantages_question,
        )

        if is_finance_advantages_question(question) and articles:
            return build_general_finance_structured_answer(facts, question, articles)

        intro, advantages, conditions, restrictions = _synthesize_generic(facts, combined, question)

    has_sources = bool(facts.sources or articles)

    if (
        not advantages
        and not conditions
        and not restrictions
        and not facts.withdrawal_conditions
        and not facts.withdrawal_effects
    ):
        if not has_sources:
            return (
                "### Réponse\n\n"
                "Les textes juridiques indexés ne permettent pas de répondre à cette question.\n\n"
                "Aucune disposition pertinente n'a été retrouvée dans les lois, décrets ou circulaires indexés."
            )
        return (
            "### Réponse\n\n"
            "Les textes retrouvés ne contiennent pas d'information permettant de répondre "
            "précisément à cette question.\n\n"
            "Les extraits consultés ne décrivent pas de disposition exploitable "
            "(montants, conditions, procédure) sur le point demandé."
        )

    advantages, conditions, restrictions = _polish_finance_sections(
        advantages, conditions, restrictions, tre=tre,
    )

    parts = ["### Réponse", "", intro, ""]

    adv_block = _render_section("Avantages", advantages)
    if adv_block:
        parts.extend([adv_block, ""])

    cond_block = _render_section("Conditions", conditions)
    if cond_block:
        parts.extend([cond_block, ""])
    elif tre:
        parts.extend(["Conditions :", "• Aucune condition supplémentaire n'est précisée dans les textes consultés.", ""])

    restr_block = _render_section("Restrictions", restrictions)
    if restr_block:
        parts.extend([restr_block, ""])

    return "\n".join(parts).strip()
