"""Renderers exchange imposant la structure selon response_format — SLM hors chemin critique."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.compact_report import LegalFacts
from investment_engine.exchange_rule_extraction import (
    _split_sentences,
    extract_compte_devises_rules,
    is_compte_devises_eligibility_question,
    is_who_can_question,
)
from investment_engine.finance_synthesis import _combined_article_text
from investment_engine.exchange_synthesis import (
    _is_vague_bullet,
    _semantic_dedupe,
    build_exchange_structured_answer,
)
from knowledge.comparison_extraction import (
    DualComparisonSubjects,
    extract_dual_comparison_subjects,
    refine_comparison_labels,
)
from knowledge.exchange_question_focus import ExchangeQuestionFocus, extract_exchange_question_focus
from knowledge.exchange_topics import (
    detect_question_topic,
    is_comparaison_comptes_devise_convertible,
)

_DEFINITION_RE = re.compile(
    r"\bqu['']est[- ]ce\s+qu['']?(?:un|une|des|le|la|les|l)\b|"
    r"\bqu['']est[- ]ce\s+que\b|"
    r"\bce\s+qu['']est\b|"
    r"\bc['']est\s+quoi\b|"
    r"\bque\s+signifie\b|"
    r"\bque\s+veut\s+dire\b|"
    r"\bd[ée]finition\b|"
    r"\bd[ée]finis(?:sez)?\b|"
    r"\bdonn(?:e|ez)(?:[- ]moi)?\s+(?:la\s+)?d[ée]finition\b|"
    r"\bexpliqu(?:e|er|ez)(?:[- ]moi)?\b|"
    r"\bm['']expliqu(?:e|er)\b|"
    r"\bpr[ée]cis(?:e|er|ez)?\b",
    re.I,
)
_PROCEDURE_RE = re.compile(
    r"\b(?:comment|procedure|demarche|etapes?|marche\s+a\s+suivre|comment\s+faire|comment\s+obtenir)\b",
    re.I,
)
_ELIGIBILITY_RE = re.compile(
    r"\bpuis[- ]?je\b|"
    r"\bpeut[- ]?(?:on|il|elle)\b|"
    r"\bpeuvent[- ]?(?:ils|elles)\b|"
    r"\bai[- ]?je\s+(?:le\s+)?droit\b|"
    r"(?<!qu['’])\best[- ]?ce\s+(?:que|possible)\b|"
    # After accent-stripping, « autorisée » → « autorisee » (optional 2nd e).
    r"\best[- ]?(?:il|elle)\s+(?:possible|autoris[ée]e?|permis[e]?)\b|"
    r"\bsont[- ]?(?:ils|elles)\s+(?:autoris[ée]e?s|permis[es]?|possibles?)\b|"
    r"\b(?:suis|sommes|est)[- ]?je\s+[ée]ligible\b",
    re.I,
)
_COMPTE_DEVISES_RE = re.compile(r"compte\s+(?:en\s+)?devises?", re.I)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def is_definition_question(question: str) -> bool:
    return bool(_DEFINITION_RE.search(_normalize(question)))


def is_procedure_question(question: str) -> bool:
    return bool(_PROCEDURE_RE.search(_normalize(question)))


def is_eligibility_question(question: str) -> bool:
    return bool(_ELIGIBILITY_RE.search(_normalize(question)))


def _subject_tokens(subject: str) -> List[str]:
    stop = {"transfert", "courant", "investissement", "compte", "devises", "dinars", "convertibles"}
    tokens = []
    for token in re.split(r"[^\wàâäéèêëïîôùûüç]+", _normalize(subject)):
        if len(token) >= 4 and token not in stop:
            tokens.append(token)
    core = _normalize(subject)
    if "transfert courant" in core:
        tokens.extend(["courant", "import", "export", "paiement", "service"])
    if "transfert" in core and "investissement" in core:
        tokens.extend(["investissement", "capitaux", "participation", "creation"])
    return list(dict.fromkeys(tokens))


def _text_for_subject(text: str, subject: str) -> str:
    tokens = _subject_tokens(subject)
    if not tokens:
        return ""
    sentences = _split_sentences(text or "")
    matched = [
        s for s in sentences
        if any(t in _normalize(s) for t in tokens)
    ]
    return " ".join(matched).strip()


def _first_definition_sentence(text: str, *, term: str) -> Optional[str]:
    term_norm = _normalize(term)
    for sentence in _split_sentences(text or ""):
        s_norm = _normalize(sentence)
        if term_norm not in s_norm and not any(t in s_norm for t in term_norm.split() if len(t) >= 5):
            continue
        if re.search(r"\best\b|\bd[ée]signe\b|\bpermet\b|\bconsiste\b|\bs'entend\b|\bregroupe\b", s_norm):
            cleaned = re.sub(r"\s+", " ", sentence.strip())
            if len(cleaned) >= 30:
                return cleaned
    for sentence in _split_sentences(text or ""):
        s_norm = _normalize(sentence)
        if term_norm.split()[0] in s_norm if term_norm else False:
            cleaned = re.sub(r"\s+", " ", sentence.strip())
            if len(cleaned) >= 40 and not _is_vague_bullet(cleaned):
                return cleaned
    return None


def _extract_aspect_bullets(text: str, *, max_items: int = 3) -> List[str]:
    bullets: List[str] = []
    for sentence in _split_sentences(text or ""):
        cleaned = re.sub(r"\s+", " ", sentence.strip())
        if len(cleaned) < 25 or _is_vague_bullet(cleaned):
            continue
        bullets.append(cleaned)
        if len(bullets) >= max_items:
            break
    return bullets


def _side_has_content(text: str, subject: str) -> bool:
    return len(_text_for_subject(text, subject)) >= 40


def _default_compte_devises_definition() -> str:
    return (
        "Un compte en devises est un compte bancaire libellé en monnaie étrangère, "
        "ouvert auprès d'un intermédiaire agréé et encadré par le Code des changes "
        "et les circulaires de la Banque Centrale de Tunisie."
    )


def build_exchange_definition_answer(
    facts: LegalFacts,
    question: str,
    articles: Optional[List[Dict[str, Any]]] = None,
    *,
    topic: Optional[str] = None,
    focus: Optional[ExchangeQuestionFocus] = None,
) -> str:
    """Format : définition (2 phrases) + conditions éventuelles."""
    articles = articles or []
    combined = _combined_article_text(articles)
    topic = topic or detect_question_topic(question)

    term = "compte en devises"
    if _COMPTE_DEVISES_RE.search(question):
        term = "compte en devises"
    elif re.search(r"transfert", question, re.I):
        m = re.search(r"(transfert[^?.]{0,40})", question, re.I)
        term = m.group(1).strip() if m else "transfert de devises"
    else:
        m = re.search(r"qu['']est[- ]ce qu['']?(?:un|une|le|la)?\s+(.+?)\??\s*$", question, re.I)
        if m:
            term = m.group(1).strip(" ?.,;")

    definition = _first_definition_sentence(combined, term=term)
    if not definition and _COMPTE_DEVISES_RE.search(question):
        definition = _default_compte_devises_definition()
    elif not definition:
        definition = (
            f"Les textes retrouvés encadrent {term}, sans fournir une définition "
            "explicite dans les extraits consultés."
        )
    elif not definition.lower().startswith(term.split()[0]):
        definition = f"{term[0].upper() + term[1:]} : {definition}"

    rules = extract_compte_devises_rules(combined, articles=articles, question=question)
    conditions = _semantic_dedupe(rules.get("conditions") or [], max_items=4)

    parts = ["### Réponse", "", "**Définition**", "", definition.strip(), ""]
    if conditions:
        parts.extend(["**Conditions éventuelles**", ""] + [f"• {c}" for c in conditions] + [""])
    elif topic == "compte_devises" and rules.get("usage"):
        usage = _semantic_dedupe(rules["usage"], max_items=2)
        if usage:
            parts.extend(["**Conditions éventuelles**", ""] + [f"• {u}" for u in usage] + [""])

    return "\n".join(parts).strip()


def build_exchange_steps_answer(
    facts: LegalFacts,
    question: str,
    articles: Optional[List[Dict[str, Any]]] = None,
    *,
    topic: Optional[str] = None,
    focus: Optional[ExchangeQuestionFocus] = None,
) -> str:
    """Format : étapes numérotées + conditions + sources (hors append_references)."""
    articles = articles or []
    combined = _combined_article_text(articles)
    topic = topic or detect_question_topic(question)
    focus = focus or extract_exchange_question_focus(question, topic=topic)

    rules = extract_compte_devises_rules(combined, articles=articles, question=question)
    steps: List[str] = list(rules.get("procedures") or [])

    if _COMPTE_DEVISES_RE.search(question):
        if not steps:
            steps = [
                "Vérifier son éligibilité au regard des catégories de bénéficiaires prévues par les circulaires BCT.",
                "Choisir une banque ou un intermédiaire agréé compétent.",
                "Rassembler les pièces justificatives exigées par la circulaire applicable.",
                "Introduire la demande d'ouverture du compte en devises.",
            ]
        else:
            canonical = [
                "Vérifier son éligibilité au regard des catégories de bénéficiaires prévues par les circulaires BCT.",
                "Choisir une banque ou un intermédiaire agréé compétent.",
            ]
            for c in canonical:
                if not any(_normalize(c)[:20] in _normalize(s) for s in steps):
                    steps.insert(0, c)

    steps = _semantic_dedupe([s for s in steps if not _is_vague_bullet(s)], max_items=6)
    conditions = _semantic_dedupe(rules.get("conditions") or [], max_items=5)

    if not steps and combined.strip():
        for sentence in _split_sentences(combined):
            if re.search(r"demande|d[ée]poser|introduire|ouverture|proc[ée]dure|pi[èe]ces", sentence, re.I):
                steps.append(re.sub(r"\s+", " ", sentence.strip()))
            if len(steps) >= 4:
                break

    parts = ["### Réponse", "", "**Étapes**", ""]
    if steps:
        for i, step in enumerate(steps, 1):
            parts.append(f"{i}. {step}")
    else:
        parts.append(
            "Les textes consultés encadrent la procédure sans décrire des étapes "
            "explicitement numérotées dans les extraits disponibles."
        )
    parts.append("")

    if conditions:
        parts.extend(["**Conditions**", ""] + [f"• {c}" for c in conditions] + [""])

    return "\n".join(parts).strip()


def build_exchange_yes_no_answer(
    facts: LegalFacts,
    question: str,
    articles: Optional[List[Dict[str, Any]]] = None,
    *,
    topic: Optional[str] = None,
    focus: Optional[ExchangeQuestionFocus] = None,
) -> str:
    """Format : réponse courte Oui/Non + explication + conditions + procédure."""
    articles = articles or []
    combined = _combined_article_text(articles)
    topic = topic or detect_question_topic(question)

    short = "Les textes consultés ne permettent pas de confirmer l'éligibilité dans les extraits disponibles."
    rules = extract_compte_devises_rules(combined, articles=articles, question=question)

    if _COMPTE_DEVISES_RE.search(question) or topic == "compte_devises":
        beneficiaries = rules.get("beneficiaries") or []
        if beneficiaries or re.search(
            r"peuvent\s+ouvrir|est\s+autoris[ée]|peut\s+ouvrir|ouverture.{0,30}compte",
            combined,
            re.I,
        ):
            short = "Oui."
            explanation = (
                "L'ouverture d'un compte en devises est prévue pour certaines catégories "
                "de bénéficiaires identifiées dans les textes retrouvés, sous réserve des "
                "conditions fixées par le Code des changes et les circulaires BCT."
            )
        else:
            explanation = (
                "Les textes retrouvés encadrent l'ouverture d'un compte en devises "
                "sans confirmer clairement l'éligibilité dans les extraits disponibles."
            )
    else:
        if re.search(r"\boui\b|peut\s+[êe]tre|est\s+possible|sont\s+possibles|autoris[ée]", combined, re.I):
            short = "Oui."
            explanation = "Les textes consultés indiquent que l'opération envisagée peut être réalisable sous conditions."
        else:
            explanation = "Les textes consultés encadrent l'opération sans confirmation explicite dans les extraits disponibles."

    conditions = _semantic_dedupe(rules.get("conditions") or [], max_items=5)
    procedures = _semantic_dedupe(rules.get("procedures") or [], max_items=4)

    parts = ["### Réponse", "", "**Réponse courte :**", "", short, "", "**Explication**", "", explanation, ""]

    if conditions:
        parts.extend(["**Conditions**", ""] + [f"• {c}" for c in conditions] + [""])

    if procedures:
        parts.extend(["**Procédure**", ""] + [f"• {p}" for p in procedures] + [""])
    elif _COMPTE_DEVISES_RE.search(question) and short.startswith("Oui"):
        parts.extend([
            "**Procédure**",
            "",
            "• Vérifier l'éligibilité et introduire la demande auprès d'un intermédiaire agréé.",
            "",
        ])

    return "\n".join(parts).strip()


def build_exchange_dual_comparison_answer(
    question: str,
    articles: Optional[List[Dict[str, Any]]] = None,
    *,
    intent: Optional[Dict[str, Any]] = None,
    subjects: Optional[DualComparisonSubjects] = None,
) -> str:
    """Tableau comparatif entre deux notions de change (ex. transfert courant vs investissement)."""
    if is_comparaison_comptes_devise_convertible(question):
        return build_exchange_structured_answer(
            LegalFacts(sources=[]), question, articles or [],
        )

    subjects = subjects or extract_dual_comparison_subjects(question, intent=intent)
    if not subjects:
        return build_exchange_structured_answer(
            LegalFacts(sources=[]), question, articles or [],
        )
    subjects = refine_comparison_labels(subjects)

    dual_chunks = (intent or {}).get("dual_subject_chunks") or {}
    text_a = _combined_article_text(list(dual_chunks.get("a") or []))
    text_b = _combined_article_text(list(dual_chunks.get("b") or []))
    combined = _combined_article_text(articles or [])

    if not text_a:
        text_a = _text_for_subject(combined, subjects.subject_a)
    if not text_b:
        text_b = _text_for_subject(combined, subjects.subject_b)

    has_a = _side_has_content(text_a or combined, subjects.subject_a)
    has_b = _side_has_content(text_b or combined, subjects.subject_b)

    if has_a and not has_b:
        side_text = text_a or _text_for_subject(combined, subjects.subject_a)
        bullets = _extract_aspect_bullets(side_text, max_items=3)
        parts = [
            "### Réponse",
            "",
            f"Les textes retrouvés permettent de décrire **{subjects.label_a}**, "
            f"mais ne contiennent pas suffisamment d'informations pour établir "
            f"une comparaison avec **{subjects.label_b}**.",
            "",
        ]
        if bullets:
            parts.extend([f"**{subjects.label_a}**", ""] + [f"• {b}" for b in bullets] + [""])
        return "\n".join(parts).strip()

    if has_b and not has_a:
        side_text = text_b or _text_for_subject(combined, subjects.subject_b)
        bullets = _extract_aspect_bullets(side_text, max_items=3)
        parts = [
            "### Réponse",
            "",
            f"Les textes retrouvés permettent de décrire **{subjects.label_b}**, "
            f"mais ne contiennent pas suffisamment d'informations pour établir "
            f"une comparaison avec **{subjects.label_a}**.",
            "",
        ]
        if bullets:
            parts.extend([f"**{subjects.label_b}**", ""] + [f"• {b}" for b in bullets] + [""])
        return "\n".join(parts).strip()

    if not has_a and not has_b:
        return (
            "### Réponse\n\n"
            "Les textes retrouvés ne contiennent pas suffisamment d'informations "
            f"pour comparer **{subjects.label_a}** et **{subjects.label_b}**."
        )

    def _aspect(label: str, text: str, subject: str) -> Tuple[str, str, str]:
        side = text or _text_for_subject(combined, subject)
        objet = _first_definition_sentence(side, term=subject) or _extract_aspect_bullets(side, max_items=1)[0:1]
        objet_str = objet[0] if isinstance(objet, list) and objet else (objet or "—")
        examples: List[str] = []
        if re.search(r"import|export|paiement|service|scolarit|sant[ée]|touris", side, re.I):
            examples.append("Importation, exportation, paiements de biens ou services")
        if re.search(r"investissement|capitaux|participation|cr[ée]ation|acquisition", side, re.I):
            examples.append("Investissement, acquisition de parts ou création d'entreprise")
        ex_str = "; ".join(examples) if examples else "—"
        auth = "—"
        if re.search(r"autorisation|accord\s+pr[ée]alable|BCT|interm[ée]diaire\s+agr[ée]", side, re.I):
            auth = "Selon les conditions et autorisations prévues par le Code des changes et les circulaires BCT"
        return (
            objet_str[:180] + ("…" if len(objet_str) > 180 else ""),
            ex_str,
            auth,
        )

    rows: List[Tuple[str, str, str]] = []
    a_obj, a_ex, a_auth = _aspect(subjects.label_a, text_a, subjects.subject_a)
    b_obj, b_ex, b_auth = _aspect(subjects.label_b, text_b, subjects.subject_b)
    rows.append(("Objet", a_obj, b_obj))
    rows.append(("Exemples", a_ex, b_ex))
    rows.append(("Autorisation / régime", a_auth, b_auth))

    intro = (
        f"Voici une comparaison entre **{subjects.label_a}** et **{subjects.label_b}** "
        "d'après les textes retrouvés."
    )
    parts = ["### Réponse", "", intro, "", "| Aspect | " + subjects.label_a + " | " + subjects.label_b + " |"]
    parts.append("| --- | --- | --- |")
    for aspect, left, right in rows:
        parts.append(f"| {aspect} | {left} | {right} |")
    parts.extend([
        "",
        "**Résumé**",
        "",
        f"• **{subjects.label_a}** et **{subjects.label_b}** relèvent de régimes distincts "
        "du Code des changes ; les conditions d'autorisation et les justificatifs diffèrent.",
        "",
    ])
    return "\n".join(parts).strip()


def build_exchange_format_answer(
    facts: LegalFacts,
    question: str,
    articles: Optional[List[Dict[str, Any]]] = None,
    *,
    intent: Optional[Dict[str, Any]] = None,
    topic: Optional[str] = None,
    focus: Optional[ExchangeQuestionFocus] = None,
) -> str:
    """Route vers le renderer imposé par response_format / unified_intent."""
    fmt = str((intent or {}).get("response_format") or "paragraph")
    unified = str((intent or {}).get("unified_intent") or "factual")

    if is_comparaison_comptes_devise_convertible(question):
        return build_exchange_structured_answer(
            facts, question, articles, topic=topic, focus=focus,
        )

    if (
        unified == "comparison"
        or fmt == "table"
        or (
            bool((intent or {}).get("is_comparison"))
            and extract_dual_comparison_subjects(question, intent=intent) is not None
        )
    ):
        return build_exchange_dual_comparison_answer(
            question, articles, intent=intent,
        )

    if fmt == "yes_no" or (unified in ("conditions", "factual") and is_eligibility_question(question)):
        return build_exchange_yes_no_answer(
            facts, question, articles, topic=topic, focus=focus,
        )

    if unified == "definition" or (fmt == "paragraph" and is_definition_question(question)):
        return build_exchange_definition_answer(
            facts, question, articles, topic=topic, focus=focus,
        )

    if unified == "procedure" or fmt == "steps" or is_procedure_question(question):
        return build_exchange_steps_answer(
            facts, question, articles, topic=topic, focus=focus,
        )

    if is_who_can_question(question) and not is_definition_question(question):
        return build_exchange_yes_no_answer(
            facts, question, articles, topic=topic, focus=focus,
        )

    return build_exchange_structured_answer(
        facts, question, articles, topic=topic, focus=focus,
    )


__all__ = [
    "build_exchange_format_answer",
    "build_exchange_definition_answer",
    "build_exchange_steps_answer",
    "build_exchange_yes_no_answer",
    "build_exchange_dual_comparison_answer",
    "is_definition_question",
    "is_procedure_question",
    "is_eligibility_question",
]
