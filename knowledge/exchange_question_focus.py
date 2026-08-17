"""Question Focus — ciblage sémantique des questions exchange avant synthèse / SLM."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from knowledge.exchange_topics import detect_question_topic


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text).strip()


@dataclass(frozen=True)
class ExchangeQuestionFocus:
    """Focus métier extrait de la question utilisateur."""

    objet: str
    action: str
    monnaie: str
    subtopic: str
    passage_keywords: Tuple[str, ...] = field(default_factory=tuple)
    user_intent: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {
            "objet": self.objet,
            "action": self.action,
            "monnaie": self.monnaie,
            "subtopic": self.subtopic,
            "user_intent": self.user_intent,
        }


_FOCUS_PROFILES: List[Tuple[re.Pattern, str, str, str, str, Tuple[str, ...]]] = [
    (
        re.compile(
            r"\bpayer\s+(?:un\s+)?fournisseur|\bfournisseur\s+(?:chinois|[ée]tranger|etranger)|"
            r"\bpaiement\s+(?:en\s+)?(?:dollar|euro|devise|usd)|"
            r"\bpayer\s+(?:en\s+)?(?:dollar|euro|usd|\$)",
            re.I,
        ),
        "paiement_fournisseur_import",
        "fournisseur étranger",
        "payer",
        "devises",
        (
            "paiement", "import", "importation", "fournisseur", "devise", "devises",
            "règlement", "reglement", "intermédiaire", "intermediaire", "banque", "change",
            "domiciliation", "facture",
        ),
    ),
    (
        re.compile(
            r"\bimporter\b|\bimportation\b|"
            r"machine\s+industrielle|equipement\s+industriel|materiel\s+industriel|"
            r"equipement\s+de\s+production|bien\s+d'?equipement",
            re.I,
        ),
        "importation_equipement",
        "équipement industriel",
        "importer",
        "devises",
        (
            "import", "importation", "douane", "domiciliation", "règlement", "reglement",
            "equipement", "machine", "matériel", "materiel", "intermédiaire", "change",
            "fournisseur", "devise", "devises",
        ),
    ),
    (
        re.compile(
            r"\bconserver|\bgarder|\bconservation|\bretenir|\bmaintenir\s+en\s+devise",
            re.I,
        ),
        "conservation_recettes_export",
        "recettes d'exportation",
        "conserver",
        "devises",
        ("conserver", "conservation", "céder", "ceder", "rapatrier", "rapatriement", "recettes", "devise", "devises"),
    ),
    (
        re.compile(r"\brapatri(?:er|ement)|\brapatrier", re.I),
        "rapatriement_recettes",
        "recettes d'exportation",
        "rapatrier",
        "devises",
        ("rapatrier", "rapatriement", "recettes", "devise", "devises", "cession"),
    ),
    (
        re.compile(r"\bc[ée]der|\bcession", re.I),
        "cession_recettes_export",
        "recettes d'exportation",
        "céder",
        "devises",
        ("céder", "ceder", "cession", "recettes", "devise", "devises", "rapatriement"),
    ),
    (
        re.compile(r"\bouvrir\s+(?:un\s+)?compte|\bcompte\s+(?:en\s+)?devise", re.I),
        "ouverture_compte_devises",
        "compte en devises",
        "ouvrir",
        "devises",
        ("ouverture", "compte", "devise", "devises", "intermédiaire", "justificatif"),
    ),
    (
        re.compile(
            r"justificatif|pieces?\s+(?:a|à)\s+fournir|documents?\s+(?:a|à)\s+fournir|"
            r"quels?\s+(?:documents?|pieces?|justificatifs?)",
            re.I,
        ),
        "justificatifs_compte_devises",
        "compte en devises",
        "fournir les justificatifs",
        "devises",
        (
            "justificatif", "document", "piece", "pieces", "attestation", "preuve",
            "dossier", "compte", "devise", "devises", "ouverture", "titulaire",
            "intermédiaire", "intermediaire", "agréé", "agree",
        ),
    ),
    (
        re.compile(r"\bcompte\s+convertible|\bdinars?\s+convertibles?", re.I),
        "compte_dinars_convertibles",
        "compte en dinars convertibles",
        "ouvrir",
        "dinars convertibles",
        ("convertible", "dinars", "compte", "ouverture"),
    ),
    (
        re.compile(r"\btransfert|\bvirement", re.I),
        "transfert_devises",
        "transfert de devises",
        "transférer",
        "devises",
        ("transfert", "virement", "devise", "devises", "change"),
    ),
]


def _infer_objet(question: str) -> str:
    q = _normalize(question)
    if re.search(r"recettes?\s+d['']?export", q):
        return "recettes d'exportation"
    if re.search(r"export", q):
        return "exportations"
    if re.search(r"import", q):
        return "importations"
    if re.search(r"compte", q):
        return "compte bancaire"
    return "opération de change"


def _infer_monnaie(question: str) -> str:
    q = _normalize(question)
    if re.search(r"dinars?\s+convertibles?", q):
        return "dinars convertibles"
    if re.search(r"devise|dollar|euro", q):
        return "devises"
    return "devises"


def _infer_devise_label(question: str) -> str:
    """Libellé devise pour intro / cas pratique (dollars, euros, devises)."""
    q = _normalize(question)
    if re.search(r"dollar|usd|\$", q):
        return "dollars américains"
    if re.search(r"euro", q):
        return "euros"
    return "devises étrangères"


def extract_exchange_question_focus(
    question: str,
    *,
    topic: Optional[str] = None,
) -> ExchangeQuestionFocus:
    """Extrait objet / action / monnaie et mots-clés de passages pertinents."""
    q = _normalize(question)
    topic = topic or detect_question_topic(question)

    for pattern, subtopic, objet, action, monnaie, keywords in _FOCUS_PROFILES:
        if pattern.search(q):
            if subtopic == "paiement_fournisseur_import":
                devise = _infer_devise_label(question)
                intent = (
                    f"L'utilisateur veut savoir s'il peut payer un fournisseur étranger "
                    f"en {devise} dans le cadre d'une importation."
                )
                monnaie = devise
            elif subtopic == "importation_equipement":
                intent = (
                    "L'utilisateur veut savoir s'il peut importer un équipement ou matériel "
                    "industriel depuis l'étranger et quelles sont les conditions applicables."
                )
                monnaie = _infer_monnaie(question)
            elif subtopic == "justificatifs_compte_devises":
                intent = (
                    "L'utilisateur demande la LISTE DES JUSTIFICATIFS / DOCUMENTS / PIÈCES "
                    "à fournir pour ouvrir un compte en devises — pas la liste des catégories "
                    "de bénéficiaires ou titulaires éligibles."
                )
                monnaie = _infer_monnaie(question)
            elif subtopic == "conservation_recettes_export":
                intent = (
                    f"L'utilisateur veut savoir UNIQUEMENT s'il peut {action} "
                    f"les {monnaie} provenant de {objet}."
                )
            else:
                intent = (
                    f"L'utilisateur veut savoir UNIQUEMENT s'il peut {action} "
                    f"les {monnaie} provenant de {objet}."
                )
            return ExchangeQuestionFocus(
                objet=objet,
                action=action,
                monnaie=monnaie,
                subtopic=subtopic,
                passage_keywords=keywords,
                user_intent=intent,
            )

    if topic == "recettes_exportation":
        return ExchangeQuestionFocus(
            objet="recettes d'exportation",
            action="traiter",
            monnaie=_infer_monnaie(question),
            subtopic="recettes_exportation",
            passage_keywords=(
                "recettes", "export", "devise", "devises", "conserver", "rapatrier", "céder", "cession",
            ),
            user_intent="L'utilisateur pose une question sur les recettes d'exportation en devises.",
        )

    return ExchangeQuestionFocus(
        objet=_infer_objet(question),
        action="effectuer l'opération",
        monnaie=_infer_monnaie(question),
        subtopic=topic or "general",
        passage_keywords=("change", "devise", "devises", "BCT", "condition"),
        user_intent="Répondre précisément à la question posée, sans généraliser au domaine entier.",
    )


def _sentence_matches_focus(sentence: str, keywords: Sequence[str]) -> bool:
    s = _normalize(sentence)
    if not s:
        return False
    return any(kw in s for kw in keywords)


def filter_text_by_focus(
    text: str,
    focus: ExchangeQuestionFocus,
    *,
    question: str = "",
) -> str:
    """Ne conserve que les phrases contenant les mots-clés du focus."""
    text = (text or "").strip()
    if not text or not focus.passage_keywords:
        return text

    from investment_engine.exchange_rule_extraction import (
        _is_irrelevant_conservation_sentence,
        _is_irrelevant_import_equipment_sentence,
        _is_irrelevant_paiement_fournisseur_sentence,
        sentence_answers_import_equipment_question,
    )

    keywords = list(focus.passage_keywords)
    if focus.subtopic == "conservation_recettes_export":
        keywords.extend(
            ("compte", "credit", "utilisation", "paiement", "import", "fournisseur", "exportateur", "plafond"),
        )
    elif focus.subtopic == "paiement_fournisseur_import":
        keywords.extend(("règlement", "reglement", "domiciliation", "facture", "contrat"))
    elif focus.subtopic == "importation_equipement":
        keywords.extend(("financement", "domiciliation", "douane", "equipement", "machine"))

    sentences = re.split(r"(?<=[.;!?])\s+|\n+", text)
    kept: List[str] = []
    for sentence in sentences:
        s = sentence.strip()
        if not s:
            continue
        if focus.subtopic == "conservation_recettes_export" and _is_irrelevant_conservation_sentence(s):
            continue
        if focus.subtopic == "paiement_fournisseur_import" and _is_irrelevant_paiement_fournisseur_sentence(s):
            continue
        if focus.subtopic == "importation_equipement":
            if _is_irrelevant_import_equipment_sentence(s):
                continue
            if not sentence_answers_import_equipment_question(s, question):
                continue
            kept.append(s)
            continue
        if _sentence_matches_focus(s, keywords):
            kept.append(s)
    if kept:
        return " ".join(kept)
    return text


def filter_articles_by_focus(
    articles: List[Dict[str, Any]],
    focus: ExchangeQuestionFocus,
    *,
    question: str = "",
) -> List[Dict[str, Any]]:
    """Filtre les chunks sur les passages liés au focus (conservation, cession, etc.)."""
    if not articles or focus.subtopic in ("general", "comparaison_comptes_devise_convertible"):
        return articles

    filtered: List[Dict[str, Any]] = []
    for article in articles:
        raw = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        if not raw:
            continue
        focused = filter_text_by_focus(raw, focus, question=question)
        if focus.subtopic == "conservation_recettes_export":
            from investment_engine.exchange_rule_extraction import _is_irrelevant_conservation_sentence

            sentences = [s.strip() for s in re.split(r"(?<=[.;!?])\s+|\n+", focused) if s.strip()]
            sentences = [s for s in sentences if not _is_irrelevant_conservation_sentence(s)]
            focused = " ".join(sentences)
        if not focused.strip():
            continue
        if not _sentence_matches_focus(focused, focus.passage_keywords):
            continue
        copy = dict(article)
        copy["chunk_text"] = focused
        if article.get("full_article_text"):
            copy["full_article_text"] = focused
        filtered.append(copy)

    if focus.subtopic == "conservation_recettes_export":
        return filtered
    return filtered or articles


def format_exchange_focus_block(focus: ExchangeQuestionFocus, *, question: str = "") -> str:
    """Bloc injecté dans le prompt SLM exchange."""
    keywords = ", ".join(focus.passage_keywords)
    base = (
        "FOCUS DE LA QUESTION (prioritaire — ne pas généraliser) :\n"
        f"- Objet : {focus.objet}\n"
        f"- Action demandée : {focus.action}\n"
        f"- Monnaie : {focus.monnaie}\n\n"
        f"{focus.user_intent}\n"
        "Ignore les autres règles générales si elles ne concernent pas cette action.\n"
        f"Ne réponds qu'avec les extraits qui parlent de : {keywords}.\n"
    )
    if focus.subtopic == "importation_equipement":
        q = (question or focus.user_intent).strip()
        return base + (
            f"\nQuestion utilisateur : {q}\n\n"
            "ÉTAPE OBLIGATOIRE AVANT D'EXTRAIRE LES CONDITIONS :\n"
            "Parmi les phrases de chaque extrait, ne retiens QUE celles qui répondent "
            "directement à cette question.\n"
            "Ignore les dispositions relatives :\n"
            "- aux investissements ou participations\n"
            "- aux valeurs mobilières\n"
            "- aux sociétés (autres que l'importation visée)\n"
            "- aux autres opérations de change sans lien avec l'importation demandée\n"
            "- aux mentions d'abrogation ou listes en annexe\n\n"
            "Retourne uniquement les conditions et procédures pertinentes pour "
            "l'importation décrite dans la question — pas l'ensemble de l'article.\n"
            "EXTRAIS les règles concrètes telles qu'elles figurent dans ces phrases filtrées.\n"
        )
    return base + (
        "EXTRAIS les règles concrètes (conditions, utilisations autorisées, plafonds, délais) "
        "telles qu'elles figurent dans les extraits — ne reformule pas en phrases vagues "
        "(« dans les conditions prévues », « respecter le régime applicable »).\n"
    )


__all__ = [
    "ExchangeQuestionFocus",
    "extract_exchange_question_focus",
    "filter_articles_by_focus",
    "filter_text_by_focus",
    "format_exchange_focus_block",
]
