"""Synthèse lisible pour le pipeline exchange (changes / BCT) — hors finance et investissement."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.exchange_rule_extraction import (
    build_compte_devises_intro,
    build_conservation_intro,
    build_paiement_fournisseur_intro,
    build_paiement_fournisseur_limites,
    compte_devises_missing_notes,
    extract_compte_devises_rules,
    extract_conservation_recettes_rules,
    extract_import_equipment_rules,
    extract_paiement_fournisseur_rules,
    filter_text_by_import_question,
    is_compte_devises_eligibility_question,
    is_exchange_vague_bullet,
    is_who_can_question,
    text_covers_import_equipment_question,
)
from investment_engine.compact_report import LegalFacts
from investment_engine.finance_synthesis import _combined_article_text, _dedupe, _is_vague_bullet, _semantic_dedupe
from knowledge.exchange_topics import (
    detect_question_topic,
    is_comparaison_comptes_devise_convertible,
    is_comparaison_resident_non_resident,
)
from knowledge.exchange_query_builder import is_import_equipment_question
from knowledge.exchange_question_focus import (
    ExchangeQuestionFocus,
    extract_exchange_question_focus,
    filter_text_by_focus,
)

TopicSynthesis = Tuple[str, List[str], List[str], List[str], List[str], List[str]]
# intro, advantages, conditions, restrictions, procedures, usage


def _yes_no_intro(question: str, affirmative: str, neutral: str) -> str:
    if is_compte_devises_eligibility_question(question) or re.search(
        r"puis[- ]?je|peut[- ]?on|est[- ]?ce\s+(?:que|possible)|ai[- ]?je\s+le\s+droit",
        question,
        re.I,
    ):
        return affirmative
    return neutral


def _render_exchange_answer(
    intro: str,
    conditions: List[str],
    restrictions: List[str],
    procedures: List[str],
    *,
    advantages: Optional[List[str]] = None,
    usage: Optional[List[str]] = None,
    usage_label: str = "Utilisation :",
    beneficiaries: Optional[List[str]] = None,
    precisions: Optional[List[str]] = None,
) -> str:
    advantages = advantages or []
    usage = usage or []
    beneficiaries = _semantic_dedupe(
        [b for b in (beneficiaries or []) if b and not is_exchange_vague_bullet(b)],
        max_items=8,
    )
    conditions = _semantic_dedupe(
        [c for c in conditions if not is_exchange_vague_bullet(c) and not _is_vague_bullet(c)],
        max_items=5,
    )
    restrictions = _semantic_dedupe(
        [r for r in restrictions if not is_exchange_vague_bullet(r) and not _is_vague_bullet(r)],
        max_items=4,
    )
    procedures = _semantic_dedupe(
        [p for p in procedures if not is_exchange_vague_bullet(p) and not _is_vague_bullet(p)],
        max_items=4,
    )
    advantages = _semantic_dedupe([a for a in advantages if not _is_vague_bullet(a)], max_items=4)
    usage = _semantic_dedupe([u for u in usage if not is_exchange_vague_bullet(u)], max_items=3)
    precisions = _dedupe([p for p in (precisions or []) if p.strip()])

    if (
        not intro.strip()
        and not conditions
        and not restrictions
        and not procedures
        and not advantages
        and not usage
        and not beneficiaries
    ):
        return ""

    parts = ["### Réponse", "", intro.strip(), ""]

    if beneficiaries:
        parts.extend(["Bénéficiaires :"] + [f"• {b}" for b in beneficiaries] + [""])

    if advantages:
        parts.extend(["Avantages :"] + [f"• {a}" for a in advantages] + [""])

    if conditions:
        parts.extend(["Conditions :"] + [f"• {c}" for c in conditions] + [""])

    if usage:
        parts.extend([usage_label] + [f"• {u}" for u in usage] + [""])

    if restrictions:
        parts.extend(["Restrictions :"] + [f"• {r}" for r in restrictions] + [""])

    if procedures:
        parts.extend(["Procédure :"] + [f"• {p}" for p in procedures] + [""])

    if precisions:
        parts.extend(["Précisions :"] + [f"• {p}" for p in precisions] + [""])

    return "\n".join(parts).strip()


def _build_cas_pratique_paiement_fournisseur(question: str) -> str:
    """Schéma opérationnel (flux) pour un paiement fournisseur étranger."""
    q = (question or "").lower()
    if re.search(r"chinois|chine", q):
        commande = "Commande auprès d'un fournisseur chinois"
    else:
        commande = "Commande auprès d'un fournisseur étranger"
    if re.search(r"dollar|usd|\$", q):
        facture = "Facture libellée en USD"
    elif re.search(r"euro", q):
        facture = "Facture libellée en EUR"
    else:
        facture = "Facture libellée en devises"

    steps = [
        "Entreprise tunisienne",
        commande,
        facture,
        "Banque tunisienne (intermédiaire agréé)",
        "Paiement du fournisseur",
    ]
    lines = ["Cas pratique", ""]
    for i, step in enumerate(steps):
        lines.append(step)
        if i < len(steps) - 1:
            lines.extend(["        │", "        ▼"])
    return "\n".join(lines)


def _build_paiement_fournisseur_resume(question: str) -> str:
    """Phrase de synthèse unique — affichée avant les sources juridiques."""
    q = (question or "").lower()
    if re.search(r"chinois|chine", q):
        fournisseur = "fournisseur chinois"
    else:
        fournisseur = "fournisseur étranger"
    if re.search(r"dollar|usd|\$", q):
        devise = "dollars"
    elif re.search(r"euro", q):
        devise = "euros"
    else:
        devise = "devises"
    return (
        f"✓ Oui, le paiement d'un {fournisseur} en {devise} est autorisé lorsque "
        "l'opération respecte la réglementation des changes et est réalisée "
        "par une banque ou un intermédiaire agréé."
    )


def _render_paiement_fournisseur_answer(
    intro: str,
    conditions: List[str],
    procedures: List[str],
    cas_pratique: str,
    limites: List[str],
    *,
    resume: str = "",
) -> str:
    conditions = _semantic_dedupe([c for c in conditions if not _is_vague_bullet(c)], max_items=6)
    procedures = _semantic_dedupe([p for p in procedures if not _is_vague_bullet(p)], max_items=4)
    limites = _semantic_dedupe([l for l in limites if l.strip()], max_items=3)

    parts = ["### Réponse", "", intro.strip(), "", "Conditions :"]
    parts.extend([f"• {c}" for c in conditions] or ["• Aucune condition supplémentaire n'est précisée dans les textes consultés."])
    parts.append("")

    if procedures:
        parts.extend(["Procédure :"] + [f"• {p}" for p in procedures] + [""])

    if cas_pratique:
        parts.extend([cas_pratique.strip(), ""])

    if limites:
        parts.extend(["Limites :"] + [f"• {l}" for l in limites] + [""])

    if resume.strip():
        parts.extend(["En résumé", "", resume.strip()])

    return "\n".join(parts).strip()


def _synthesize_paiement_fournisseur_import(
    text: str,
    question: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Réponse ciblée : paiement d'un fournisseur étranger en devise (importation)."""
    rules = extract_paiement_fournisseur_rules(text, articles=articles)
    intro = build_paiement_fournisseur_intro(question, text=text)

    conditions: List[str] = [
        "Le paiement doit correspondre à une opération d'importation autorisée.",
    ]
    if re.search(r"interm[ée]diaire\s+agr[ée]|banque|change", text, re.I):
        conditions.append(
            "Le règlement est effectué en devises par un intermédiaire agréé."
        )
    if re.search(r"facture|contrat", text, re.I):
        conditions.append(
            "Les justificatifs commerciaux exigés doivent être fournis (facture, contrat, etc.)."
        )
    elif re.search(r"justificatif|pi[èe]ces?\s+justificatives", text, re.I):
        conditions.append(
            "Fournir les justificatifs exigés par l'intermédiaire agréé ou la banque."
        )
    if re.search(r"domiciliation|d[ée]claration\s+douani[èe]re", text, re.I):
        conditions.append(
            "Respecter les obligations de domiciliation ou de déclaration douanière."
        )
    if re.search(r"autorisation|agr[ée]ment", text, re.I):
        conditions.append(
            "Obtenir les autorisations requises selon les textes applicables."
        )

    for item in rules.get("conditions") or []:
        if item not in conditions and not _is_vague_bullet(item):
            conditions.append(item)

    procedures = list(rules.get("procedures") or [])
    if re.search(r"interm[ée]diaire\s+agr[ée]", text, re.I) and not procedures:
        procedures.append(
            "Passer par une banque ou un intermédiaire agréé pour le règlement en devises."
        )

    cas_pratique = _build_cas_pratique_paiement_fournisseur(question)
    limites = build_paiement_fournisseur_limites(text)
    resume = _build_paiement_fournisseur_resume(question)

    return _render_paiement_fournisseur_answer(
        intro, conditions, procedures, cas_pratique, limites, resume=resume,
    )


_IMPORT_CONTENT_RE = re.compile(
    r"import(?:ation|ateur)?|importer|domiciliation|douane|"
    r"commerce\s+ext[ée]rieur|lettre\s+de\s+cr[ée]dit|remise\s+documentaire|"
    r"r[èe]glement.{0,40}(?:import|fournisseur|[ée]tranger)|"
    r"interm[ée]diaire\s+agr[ée].{0,50}(?:import|change|devise)",
    re.I,
)

_TOPIC_MISMATCH_LABELS: Dict[str, str] = {
    "avantages": "les avantages ou incitations à l'investissement",
    "developpement_regional": "les avantages liés au développement régional",
    "conditions": "les conditions d'éligibilité",
    "financement": "les dispositifs de financement",
    "energie_renouvelable": "les dispositifs relatifs aux énergies renouvelables",
}

_ORIGIN_COUNTRY_LABELS: Dict[str, str] = {
    "allemagne": "l'Allemagne",
    "chine": "la Chine",
    "france": "la France",
    "italie": "l'Italie",
    "espagne": "l'Espagne",
    "turquie": "la Turquie",
}


def _infer_import_object(question: str) -> str:
    q = (question or "").lower()
    if re.search(r"machine\s+industrielle", q):
        return "machine industrielle"
    if re.search(r"[ée]quipement|mat[ée]riel", q):
        return "équipement industriel"
    return "bien d'équipement"


def _infer_import_origin(question: str) -> str:
    q = (question or "").lower()
    for key, label in _ORIGIN_COUNTRY_LABELS.items():
        if key in q:
            return label
    if re.search(r"[ée]tranger|depuis\s+l['']", q):
        return "l'étranger"
    return "l'étranger"


def _text_covers_import_question(text: str, question: str = "") -> bool:
    return text_covers_import_equipment_question(text, question)


def _collect_mismatch_topic_bullets(articles: List[Dict[str, Any]]) -> List[str]:
    from knowledge.legal_reasoner import _classify_legal_topics

    found: List[str] = []
    seen: set = set()
    for article in articles:
        bundle = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        for topic in _classify_legal_topics(bundle):
            label = _TOPIC_MISMATCH_LABELS.get(topic)
            if label and label not in seen:
                seen.add(label)
                found.append(label)
    return found


def _build_import_mismatch_answer(question: str, articles: List[Dict[str, Any]]) -> str:
    """Réponse lorsque les textes retrouvés ne traitent pas directement l'importation."""
    obj = _infer_import_object(question)
    origin = _infer_import_origin(question)
    intro = (
        f"Les textes juridiques retrouvés ne traitent pas directement des conditions "
        f"d'importation d'une {obj} depuis {origin}."
    )
    bullets = _collect_mismatch_topic_bullets(articles)
    parts = ["### Réponse", "", intro, ""]
    if bullets:
        parts.extend(
            ["Les documents retrouvés concernent principalement :"]
            + [f"• {b}" for b in bullets]
        )
    else:
        parts.append(
            "Les documents retrouvés ne contiennent pas de disposition identifiable "
            "sur les conditions d'importation recherchées."
        )
    return "\n".join(parts).strip()


def _build_cas_pratique_importation_equipement(question: str) -> str:
    origin = _infer_import_origin(question)
    origin_short = origin.replace("l'", "").capitalize() if origin.startswith("l'") else origin
    obj = _infer_import_object(question)
    obj_label = "Machine industrielle" if "machine" in obj else "Équipement industriel"
    steps = [
        "Entreprise tunisienne",
        f"Commande auprès d'un fournisseur ({origin_short})",
        obj_label,
        "Déclaration / domiciliation selon les textes applicables",
        "Banque tunisienne (intermédiaire agréé)",
        "Règlement et réception de l'importation",
    ]
    lines = ["Cas pratique", ""]
    for i, step in enumerate(steps):
        lines.append(step)
        if i < len(steps) - 1:
            lines.extend(["        │", "        ▼"])
    return "\n".join(lines)


def _build_importation_equipement_resume(question: str) -> str:
    obj = _infer_import_object(question)
    origin = _infer_import_origin(question)
    return (
        f"✓ Oui, l'importation d'une {obj} depuis {origin} est possible lorsque "
        "l'opération respecte la réglementation des changes et est réalisée "
        "dans les conditions prévues par les textes applicables."
    )


def _synthesize_importation_equipement(
    text: str,
    question: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Réponse ciblée : importation d'équipement / matériel industriel."""
    obj = _infer_import_object(question)
    origin = _infer_import_origin(question)
    focused = filter_text_by_import_question(text, question)
    if articles and not focused.strip():
        full = _combined_article_text(articles)
        focused = filter_text_by_import_question(full, question)

    rules = extract_import_equipment_rules(focused, question, articles=articles)
    intro = _yes_no_intro(
        question,
        (
            f"Oui, l'importation d'une {obj} depuis {origin} est possible lorsque "
            "l'opération respecte la réglementation des changes et les textes "
            "applicables au commerce extérieur."
        ),
        (
            f"L'importation d'une {obj} depuis {origin} est encadrée par le Code des "
            "changes et les circulaires BCT applicables."
        ),
    )

    conditions: List[str] = list(rules.get("conditions") or [])
    if focused.strip() and not conditions:
        conditions.append(
            "L'importation doit correspondre à une opération autorisée par la réglementation des changes."
        )
    elif focused.strip():
        base = "L'importation doit correspondre à une opération autorisée par la réglementation des changes."
        if base not in conditions:
            conditions.insert(0, base)

    procedures = list(rules.get("procedures") or [])
    limites = build_paiement_fournisseur_limites(focused or text)
    cas_pratique = _build_cas_pratique_importation_equipement(question)
    resume = _build_importation_equipement_resume(question)

    parts = ["### Réponse", "", intro.strip(), "", "Conditions :"]
    conditions = _semantic_dedupe([c for c in conditions if not _is_vague_bullet(c)], max_items=6)
    if conditions:
        parts.extend([f"• {c}" for c in conditions])
    else:
        parts.append(
            "• Les textes consultés ne précisent pas de condition additionnelle "
            "directement applicable à cette importation."
        )
    parts.append("")

    if procedures:
        procedures = _semantic_dedupe(procedures, max_items=4)
        parts.extend(["Procédure :"] + [f"• {p}" for p in procedures] + [""])

    restrictions = _semantic_dedupe(
        [r for r in (rules.get("restrictions") or []) if not _is_vague_bullet(r)],
        max_items=3,
    )
    if restrictions:
        parts.extend(["Restrictions :"] + [f"• {r}" for r in restrictions] + [""])

    parts.extend([cas_pratique.strip(), ""])

    if limites:
        limites = _semantic_dedupe(limites, max_items=3)
        parts.extend(["Limites :"] + [f"• {l}" for l in limites] + [""])

    parts.extend(["En résumé", "", resume.strip()])
    return "\n".join(parts).strip()


def _render_comparaison_comptes_answer(
    intro: str,
    rows: List[Tuple[str, str]],
    *,
    differences: Optional[List[str]] = None,
) -> str:
    """Tableau comparatif explicite compte devises vs dinars convertibles."""
    differences = differences or []
    rows = [
        (left.strip(), right.strip())
        for left, right in rows
        if left.strip() and right.strip() and not _is_vague_bullet(left) and not _is_vague_bullet(right)
    ]
    if not rows:
        return ""

    parts = ["### Réponse", "", intro.strip(), "", "Comparaison :", ""]
    parts.append("| Compte en devises | Compte en dinars convertibles |")
    parts.append("| --- | --- |")
    for left, right in rows:
        parts.append(f"| {left} | {right} |")
    parts.append("")

    differences = _semantic_dedupe([d for d in differences if not _is_vague_bullet(d)], max_items=3)
    if differences:
        parts.extend(["**Résumé**", ""] + [f"• {d}" for d in differences] + [""])

    return "\n".join(parts).strip()


def _synthesize_compte_devises_vs_convertibles(text: str, question: str) -> str:
    intro = (
        "Le compte en devises et le compte en dinars convertibles sont deux types de comptes "
        "distincts, encadrés par le Code des changes et les circulaires de la Banque Centrale."
    )

    rows: List[Tuple[str, str]] = [
        ("Monnaie étrangère (devises)", "Dinars tunisiens convertibles"),
        ("Alimenté en devises", "Alimenté en dinars"),
        (
            "Paiements internationaux",
            "Convertibilité selon les textes BCT",
        ),
        (
            "Régime encadré par la Circulaire BCT n°2019-01",
            "Régime encadré par les circulaires BCT applicables aux comptes convertibles",
        ),
    ]

    if re.search(r"non[- ]?r[ée]sident|r[ée]sident", text, re.I):
        rows.append(
            (
                "Éligibilité selon le statut résident / non-résident (Circulaire 2019-01)",
                "Éligibilité selon les catégories de titulaires prévues par les circulaires BCT",
            ),
        )
    if re.search(r"export|import|rapatriement", text, re.I):
        rows[2] = (
            "Importation, exportation, rapatriement et paiements internationaux",
            "Convertibilité pour les opérations autorisées selon les textes applicables",
        )

    differences: List[str] = []
    if re.search(r"plafond|limit[ée]|autorisation", text, re.I):
        differences.append(
            "Les plafonds, autorisations et restrictions d'utilisation diffèrent selon le type de compte."
        )

    return _render_comparaison_comptes_answer(intro, _dedupe_rows(rows), differences=differences)


def _dedupe_rows(rows: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    seen: set = set()
    out: List[Tuple[str, str]] = []
    for left, right in rows:
        key = (left.casefold(), right.casefold())
        if key not in seen:
            seen.add(key)
            out.append((left, right))
    return out


def _article_source_label(article: Dict[str, Any]) -> str:
    label = (article.get("article_label") or "").strip()
    title = (article.get("title") or article.get("law_title") or article.get("source_file") or "").strip()
    if label and title:
        return f"{title} — {label}"
    return label or title or "—"


def _extract_status_definition(
    articles: List[Dict[str, Any]],
    *,
    side: str,
) -> Optional[str]:
    """Extrait une phrase de définition résident / non-résident depuis les chunks."""
    from investment_engine.exchange_rule_extraction import _clean_bullet, _split_sentences

    if side == "resident":
        side_re = re.compile(
            r"personne\s+r[ée]sidante|personnes?\s+r[ée]sidantes|r[ée]sidant(?:e)?s?\s+(?:en\s+)?tunisie",
            re.I,
        )
        reject_re = re.compile(r"non[- ]?r[ée]sid", re.I)
    else:
        side_re = re.compile(
            r"personne\s+non[- ]?r[ée]sidante|personnes?\s+non[- ]?r[ée]sidantes|non[- ]?r[ée]sid",
            re.I,
        )
        reject_re = None

    defn_re = re.compile(
        r"d[ée]fin|entend|vis[ée]|d[ée]sign|consid[ée]r[ée]|statut|r[ée]gime",
        re.I,
    )

    best: Optional[tuple[int, str]] = None
    for article in articles or []:
        text = _combined_article_text([article])
        for sentence in _split_sentences(text):
            if not side_re.search(sentence):
                continue
            if reject_re and reject_re.search(sentence) and side == "resident":
                continue
            if len(sentence) < 25:
                continue
            if is_exchange_vague_bullet(sentence):
                continue
            if re.search(r"contrat conclu|part en dinars|circulaire n", sentence, re.I):
                if not re.search(r"personne\s+(?:non[- ]?)?r[ée]sidante?\s+est|d[ée]fin", sentence, re.I):
                    continue
            score = len(sentence)
            if defn_re.search(sentence):
                score += 50
            if re.search(r"titre\s+ii|definitions|personne\s+(?:non[- ]?)?r[ée]sidante?\s+est", sentence, re.I):
                score += 40
            if re.search(r"code des changes", sentence, re.I):
                score += 20
            bullet = _clean_bullet(sentence, max_len=200)
            if best is None or score > best[0]:
                best = (score, bullet)
    return best[1] if best else None


def _extract_status_regime(articles: List[Dict[str, Any]], *, side: str) -> Optional[str]:
    from investment_engine.exchange_rule_extraction import _clean_bullet, _split_sentences

    pattern = (
        re.compile(r"r[ée]gime\s+r[ée]sid|r[ée]sidant.{0,40}op[ée]ration", re.I)
        if side == "resident"
        else re.compile(r"r[ée]gime\s+non[- ]?r[ée]sid|non[- ]?r[ée]sid.{0,40}op[ée]ration", re.I)
    )
    for article in articles or []:
        text = _combined_article_text([article])
        for sentence in _split_sentences(text):
            if pattern.search(sentence) and len(sentence) >= 25:
                bullet = _clean_bullet(sentence, max_len=180)
                if not is_exchange_vague_bullet(bullet):
                    return bullet
    return None


def build_resident_status_comparison_answer(
    question: str,
    articles_resident: List[Dict[str, Any]],
    articles_non_resident: List[Dict[str, Any]],
) -> str:
    """Comparaison résident vs non-résident — définitions et régimes (Code des changes)."""
    intro = (
        "Selon le Code des changes, la **personne résidente** et la **personne non-résidente** "
        "relèvent de statuts juridiques distincts encadrant leurs opérations de change."
    )

    def_res = _extract_status_definition(articles_resident, side="resident")
    def_non = _extract_status_definition(articles_non_resident, side="non_resident")
    regime_res = _extract_status_regime(articles_resident, side="resident")
    regime_non = _extract_status_regime(articles_non_resident, side="non_resident")

    rows: List[Tuple[str, str]] = []
    if def_res or def_non:
        rows.append((
            def_res or "Définition non détaillée dans les extraits consultés.",
            def_non or "Définition non détaillée dans les extraits consultés.",
        ))
    if regime_res or regime_non:
        rows.append((
            regime_res or "Régime des opérations de change applicable aux résidents.",
            regime_non or "Régime spécifique des non-résidents selon le Code des changes.",
        ))

    src_res = _article_source_label(articles_resident[0]) if articles_resident else "—"
    src_non = _article_source_label(articles_non_resident[0]) if articles_non_resident else "—"
    if src_res != "—" or src_non != "—":
        rows.append((src_res, src_non))

    if not rows:
        return (
            "### Réponse\n\n"
            "Les textes indexés ne permettent pas de comparer précisément les définitions de "
            "**personne résidente** et **personne non-résidente** dans les extraits consultés.\n\n"
            "Consultez notamment le **Titre II (Définitions)** du Code des changes et les articles "
            "définissant le régime des résidents et des non-résidents."
        )

    parts = ["### Réponse", "", intro, "", "| Personne résidente | Personne non-résidente |", "| --- | --- |"]
    aspect_labels = ["Définition / statut", "Régime applicable", "Source juridique"]
    for i, (left, right) in enumerate(rows):
        label = aspect_labels[i] if i < len(aspect_labels) else "Élément comparé"
        parts.append(f"| **{label}** — {left} | **{label}** — {right} |")

    differences: List[str] = []
    if def_res and def_non and def_res.casefold() != def_non.casefold():
        differences.append(
            "Les définitions juridiques de résident et de non-résident ne sont pas identiques "
            "dans le Code des changes."
        )
    if regime_res or regime_non:
        differences.append(
            "Les opérations de change autorisées diffèrent selon que la personne relève du régime "
            "résident ou non-résident."
        )

    parts.extend(["", "**Résumé**", ""])
    if differences:
        parts.extend([f"• {d}" for d in _semantic_dedupe(differences, max_items=3)])
    else:
        parts.append(
            "Les textes consultés distinguent le statut de personne résidente et de personne "
            "non-résidente ; voir le tableau ci-dessus."
        )

    # Sources : uniquement celles prouvées par le contenu réellement affiché.
    # On réutilise _resolve_used_sources (Preuve 1 : fact_provenance,
    # Preuve 2 : fragment 6 mots) pour ne garder que les articles contributeurs.
    body_so_far = "\n".join(parts).strip()
    try:
        from investment_engine.compact_report import LegalFacts as _LF
        from investment_engine.response_preparation import _resolve_used_sources
        _combined_articles = list(articles_resident or []) + list(articles_non_resident or [])
        # Construire un LegalFacts minimal sans provenance explicite
        # (les preuves reposent sur l'empreinte textuelle)
        _facts = _LF(sources=[], fact_provenance={})
        resolved_sources = _resolve_used_sources(body_so_far, _facts, _combined_articles)
        if not resolved_sources:
            # Fallback : prendre uniquement les sources du premier article de chaque côté
            # (seuls articles susceptibles d'avoir fourni def_res et def_non)
            for _art in (
                (articles_resident[:1] if articles_resident else [])
                + (articles_non_resident[:1] if articles_non_resident else [])
            ):
                _src = _article_source_label(_art)
                if _src != "—" and _src not in resolved_sources:
                    resolved_sources.append(_src)
    except Exception:
        # Si _resolve_used_sources échoue, construire manuellement
        resolved_sources = []
        _seen: set = set()
        for _art in (
            (articles_resident[:1] if articles_resident else [])
            + (articles_non_resident[:1] if articles_non_resident else [])
        ):
            _src = _article_source_label(_art)
            if _src != "—" and _src not in _seen:
                _seen.add(_src)
                resolved_sources.append(_src)

    if resolved_sources:
        parts.extend(["", "Sources juridiques :"] + [f"• {s}" for s in resolved_sources])

    return "\n".join(parts).strip()


def _build_compte_devises_answer(
    text: str,
    question: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Réponse compte en devises — bénéficiaires d'abord, sans contenu inventé."""
    from knowledge.person_type_extraction import filter_articles_for_person_type, is_tre_person_question

    filtered_articles = articles
    if articles and is_tre_person_question(question):
        filtered_articles = filter_articles_for_person_type(articles, "TRE")

    rules = extract_compte_devises_rules(
        text, articles=filtered_articles, question=question,
    )
    synth_text = text
    if filtered_articles:
        synth_text = _combined_article_text(filtered_articles)
    intro = build_compte_devises_intro(
        question,
        beneficiaries=rules["beneficiaries"],
        text=synth_text,
    )
    precisions = compte_devises_missing_notes(synth_text, question)
    who_can = is_who_can_question(question)
    tre_eligibility = is_tre_person_question(question) and is_compte_devises_eligibility_question(question)
    return _render_exchange_answer(
        intro,
        [] if who_can else rules["conditions"],
        [] if who_can else rules["restrictions"],
        [] if who_can else rules["procedures"],
        usage=None if (who_can or tre_eligibility) else rules["usage"],
        beneficiaries=rules["beneficiaries"] if who_can else None,
        precisions=precisions if who_can else None,
    )


def _synthesize_compte_devises(
    text: str,
    question: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> TopicSynthesis:
    """Compatibilité _synthesize_by_topic — préférer _build_compte_devises_answer."""
    rules = extract_compte_devises_rules(text, articles=articles, question=question)
    intro = build_compte_devises_intro(question, beneficiaries=rules["beneficiaries"], text=text)
    return intro, rules["beneficiaries"], rules["conditions"], rules["restrictions"], rules["procedures"], rules["usage"]


def _synthesize_compte_dinars_convertibles(text: str, question: str) -> TopicSynthesis:
    rules = extract_compte_devises_rules(text, question=question)
    intro = build_compte_devises_intro(question, beneficiaries=rules["beneficiaries"], text=text)
    if not is_who_can_question(question):
        intro = (
            "Voici ce que précisent les textes retrouvés concernant le compte en dinars convertibles."
        )
    return intro, rules["beneficiaries"], rules["conditions"], rules["restrictions"], rules["procedures"], rules["usage"]


def _synthesize_import_export(text: str, question: str, *, importation: bool) -> TopicSynthesis:
    theme = "importation" if importation else "exportation"
    intro = _yes_no_intro(
        question,
        f"Oui, les opérations d'{theme} sont encadrées par le Code des changes et les textes d'application.",
        f"Les opérations d'{theme} sont régies par le Code des changes et les textes d'application.",
    )
    conditions: List[str] = []
    restrictions: List[str] = []
    procedures: List[str] = []

    if re.search(r"autorisation|agrément|d[ée]claration", text, re.I):
        conditions.append("Obtenir les autorisations ou déclarations requises selon les textes applicables.")
    if re.search(r"domiciliation|d[ée]claration\s+douani[èe]re", text, re.I):
        conditions.append("Respecter les obligations de domiciliation ou de déclaration douanière.")
    if importation and re.search(r"paiement|devise|change", text, re.I):
        conditions.append("Effectuer le règlement dans les conditions prévues par la réglementation des changes.")
    if not importation and re.search(r"rapatriement|recettes?", text, re.I):
        conditions.append("Respecter les obligations de rapatriement ou de cession des recettes en devises.")
    if re.search(r"interm[ée]diaire\s+agr[ée]", text, re.I):
        procedures.append("Passer, le cas échéant, par un intermédiaire agréé pour les opérations de change.")
    if re.search(r"interdit|restriction|plafond", text, re.I):
        restrictions.append("Certaines opérations ou montants peuvent être soumis à des restrictions.")

    if not conditions:
        conditions.append("Se conformer aux dispositions du Code des changes et des circulaires BCT applicables.")

    return intro, [], _dedupe(conditions), _dedupe(restrictions), _dedupe(procedures), []


def _synthesize_conservation_recettes_export(
    text: str,
    question: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> TopicSynthesis:
    rules = extract_conservation_recettes_rules(text, articles=articles)
    intro = build_conservation_intro(question, rules)

    conditions = [
        "Les recettes doivent provenir d'opérations d'exportation.",
        "Les conditions prévues par la Circulaire BCT n°2016-10 doivent être respectées.",
    ]
    usages = [
        "Les devises peuvent être utilisées uniquement dans le cadre des opérations "
        "autorisées par la réglementation des changes.",
    ]
    restrictions = [
        "Toute autre utilisation non prévue par les textes est soumise aux règles "
        "applicables en matière de change.",
    ]

    # Enrichir avec une règle chiffrée extraite des articles, si présente.
    for item in rules.get("restrictions") or []:
        if re.search(r"\d+\s*%|plafond|rapatri|cession", item, re.I):
            if item not in restrictions:
                restrictions.append(item)

    return intro, [], _dedupe(conditions), _dedupe(restrictions), [], _dedupe(usages)


def _synthesize_transfert(text: str, question: str) -> TopicSynthesis:
    intro = _yes_no_intro(
        question,
        "Oui, les transferts de devises sont possibles sous réserve des conditions prévues "
        "par le Code des changes et les circulaires BCT.",
        "Les transferts de devises sont encadrés par le Code des changes et les circulaires BCT.",
    )
    conditions: List[str] = []
    procedures: List[str] = []

    if re.search(r"allocation|motif|justificatif", text, re.I):
        conditions.append("Justifier le motif du transfert et respecter les plafonds ou allocations applicables.")
    if re.search(r"interm[ée]diaire\s+agr[ée]|banque", text, re.I):
        procedures.append("Effectuer l'opération par l'intermédiaire d'une banque ou d'un intermédiaire agréé.")
    if re.search(r"autorisation\s+BCT|accord\s+pr[ée]alable", text, re.I):
        conditions.append("Obtenir, le cas échéant, l'autorisation préalable de la Banque Centrale.")

    if not conditions:
        conditions.append("Respecter les conditions de change applicables au type de transfert demandé.")

    return intro, [], _dedupe(conditions), [], _dedupe(procedures), []


def _synthesize_allocation(text: str, question: str, kind: str) -> TopicSynthesis:
    labels = {
        "allocation_touristique": "allocation touristique",
        "allocation_etudes": "allocation pour études à l'étranger",
        "allocation_affaires": "allocation pour missions professionnelles",
        "allocation_sante": "allocation pour soins à l'étranger",
    }
    label = labels.get(kind, "allocation de devises")
    intro = _yes_no_intro(
        question,
        f"Oui, une {label} peut être accordée dans les conditions prévues par les circulaires BCT.",
        f"La {label} est encadrée par les circulaires BCT et le Code des changes.",
    )
    conditions: List[str] = []
    procedures: List[str] = []

    if re.search(r"plafond|montant|maximum", text, re.I):
        conditions.append("Respecter le plafond ou le montant maximal prévu pour ce type d'allocation.")
    if re.search(r"justificatif|pi[èe]ces?", text, re.I):
        conditions.append("Fournir les justificatifs exigés pour l'opération (voyage, études, mission, etc.).")
    if re.search(r"demande|d[ée]claration", text, re.I):
        procedures.append("Introduire une demande auprès de la banque ou de l'intermédiaire agréé compétent.")

    if not conditions:
        conditions.append(f"Remplir les conditions d'octroi de la {label} prévues par les textes applicables.")

    return intro, [], _dedupe(conditions), [], _dedupe(procedures), []


def _synthesize_generic_exchange(text: str, question: str) -> TopicSynthesis:
    intro = _yes_no_intro(
        question,
        "Oui, l'opération envisagée peut être réalisable sous réserve des conditions prévues "
        "par le Code des changes et les circulaires BCT.",
        "Les textes consultés encadrent l'opération de change envisagée.",
    )
    conditions: List[str] = []
    restrictions: List[str] = []
    procedures: List[str] = []

    if re.search(r"interm[ée]diaire\s+agr[ée]", text, re.I):
        conditions.append("Passer, le cas échéant, par un intermédiaire agréé.")
    if re.search(r"autorisation|agrément", text, re.I):
        conditions.append("Obtenir les autorisations requises selon les textes applicables.")
    if re.search(r"condition|[ée]ligib", text, re.I):
        conditions.append("Respecter les conditions d'éligibilité mentionnées dans les textes consultés.")
    if re.search(r"interdit|restriction|plafond", text, re.I):
        restrictions.append("Certaines limites ou restrictions sont prévues par la réglementation des changes.")
    if re.search(r"proc[ée]dure|demande|d[ée]claration", text, re.I):
        procedures.append("Suivre la procédure de demande ou de déclaration prévue par les textes consultés.")

    if not conditions:
        conditions.append(
            "Se conformer aux dispositions du Code des changes et des circulaires BCT applicables."
        )

    return intro, [], _dedupe(conditions), _dedupe(restrictions), _dedupe(procedures), []


def _synthesize_by_topic(
    topic: str,
    text: str,
    question: str,
    *,
    focus: Optional[ExchangeQuestionFocus] = None,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> TopicSynthesis:
    if focus and focus.subtopic == "conservation_recettes_export":
        return _synthesize_conservation_recettes_export(text, question, articles=articles)
    if topic == "recettes_exportation" and focus and focus.action in ("conserver", "rapatrier", "céder"):
        return _synthesize_conservation_recettes_export(text, question, articles=articles)
    if topic == "compte_devises" or (focus and focus.subtopic == "ouverture_compte_devises"):
        return _synthesize_compte_devises(text, question, articles=articles)
    if topic == "compte_dinars_convertibles":
        return _synthesize_compte_dinars_convertibles(text, question)
    if topic == "importation":
        return _synthesize_import_export(text, question, importation=True)
    if topic in ("exportation", "recettes_exportation", "rapatriement_recettes"):
        return _synthesize_import_export(text, question, importation=False)
    if topic in ("transferts", "paiement_international"):
        return _synthesize_transfert(text, question)
    if topic.startswith("allocation_"):
        return _synthesize_allocation(text, question, topic)
    return _synthesize_generic_exchange(text, question)


def build_exchange_structured_answer(
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Dict[str, Any]]] = None,
    *,
    topic: Optional[str] = None,
    focus: Optional[ExchangeQuestionFocus] = None,
) -> str:
    """Réponse exchange structurée — synthèse par thème métier."""
    articles = articles or []
    focus = focus or extract_exchange_question_focus(question, topic=topic)
    combined_full = _combined_article_text(articles)
    combined = combined_full
    topic = topic or detect_question_topic(question)
    who_can_compte = is_who_can_question(question) and (
        topic == "compte_devises"
        or (focus and focus.subtopic == "ouverture_compte_devises")
    )
    if focus.passage_keywords and not who_can_compte:
        combined = filter_text_by_focus(combined_full, focus, question=question)

    if is_comparaison_comptes_devise_convertible(question):
        topic = "comparaison_comptes_devise_convertible"
        body = _synthesize_compte_devises_vs_convertibles(combined, question)
        if body:
            return body

    if not combined.strip() and not facts.sources:
        return (
            "### Réponse\n\n"
            "Les textes juridiques indexés ne permettent pas de répondre à cette question.\n\n"
            "Aucune disposition pertinente n'a été retrouvée dans les lois, décrets ou circulaires indexés."
        )

    if focus and focus.subtopic == "paiement_fournisseur_import":
        body = _synthesize_paiement_fournisseur_import(combined, question, articles=articles)
        if body:
            return body

    is_import_q = is_import_equipment_question(question) or (
        focus and focus.subtopic == "importation_equipement"
    )
    if is_import_q:
        if not _text_covers_import_question(combined, question):
            return _build_import_mismatch_answer(question, articles)
        focused_combined = filter_text_by_import_question(combined, question)
        body = _synthesize_importation_equipement(
            focused_combined or combined, question, articles=articles,
        )
        if body:
            return body

    if topic == "compte_devises" or (focus and focus.subtopic == "ouverture_compte_devises"):
        synth_text = combined_full if who_can_compte else combined
        body = _build_compte_devises_answer(synth_text, question, articles=articles)
        if body:
            return body

    intro, advantages, conditions, restrictions, procedures, usage = _synthesize_by_topic(
        topic, combined, question, focus=focus, articles=articles,
    )
    usage_label = "Utilisation :"
    if focus and focus.subtopic == "conservation_recettes_export":
        usage_label = "Utilisation :"
    elif topic == "recettes_exportation":
        usage_label = "Utilisation :"

    beneficiaries = advantages if (topic == "compte_devises" or is_who_can_question(question)) else None
    body = _render_exchange_answer(
        intro,
        conditions,
        restrictions,
        procedures,
        advantages=None if beneficiaries else advantages,
        usage=usage,
        usage_label=usage_label,
        beneficiaries=beneficiaries,
        precisions=compte_devises_missing_notes(combined, question)
        if topic == "compte_devises" or (focus and focus.subtopic == "ouverture_compte_devises")
        else None,
    )
    if body:
        return body

    return (
        "### Réponse\n\n"
        "Les textes juridiques indexés ne permettent pas de répondre à cette question.\n\n"
        "Aucune disposition pertinente n'a été retrouvée dans les lois, décrets ou circulaires indexés."
    )
