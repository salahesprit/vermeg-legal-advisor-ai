"""Extraction de règles concrètes depuis les extraits exchange — sans reformulation vague."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from investment_engine.finance_synthesis import _dedupe, _is_vague_bullet

RuleBuckets = Dict[str, List[str]]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text).strip()


def _split_sentences(text: str) -> List[str]:
    text = (text or "").strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.;!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def _clean_bullet(sentence: str, *, max_len: int = 280) -> str:
    s = re.sub(r"\s+", " ", (sentence or "").strip())
    if not s:
        return ""
    if s[0].islower():
        s = s[0].upper() + s[1:]
    if s[-1] not in ".!?":
        s += "."
    return s


_IRRELEVANT_CONSERVATION = re.compile(
    r"(?:"
    r"interm[ée]diaire.{0,50}conserver.{0,50}dossier|"
    r"autorisation d.exportation de devises.{0,40}billets|"
    r"formule «[abc]»|"
    r"voyageur.{0,20}r[ée]sident|"
    r"services des douanes|"
    r"sortie du territoire"
    r")",
    re.I,
)


def _is_irrelevant_conservation_sentence(sentence: str) -> bool:
    return bool(_IRRELEVANT_CONSERVATION.search(_normalize(sentence)))


def _sentence_is_on_topic(sentence: str, keywords: Sequence[str]) -> bool:
    s = _normalize(sentence)
    return any(kw in s for kw in keywords)


def _is_usable_bullet(text: str) -> bool:
    if _is_vague_bullet(text):
        return False
    t = (text or "").strip()
    if len(t) < 18:
        return False
    if re.search(r"\bplaf\.|\bl['']allocation| avec un\.?$| biens ou de l", t, re.I):
        return False
    if t.count("(") != t.count(")"):
        return False
    if re.search(r"respecter le r[ée]gime applicable", t, re.I):
        return False
    return True


def _reformulate_sentence(sentence: str, category: str) -> str:
    """Transforme une phrase d'article en puce lisible sans la vider de sens."""
    s = sentence.strip()
    s = re.sub(r"\s+", " ", s)
    if category == "condition" and not re.match(r"^(les|le|la|l'|un|une|des|il|elle|tout)", s, re.I):
        if re.search(r"doit|devoir|tenu|oblig", s, re.I):
            return _clean_bullet(s)
        return _clean_bullet(f"Condition : {s}")
    if category == "usage" and re.search(r"peut|autoris|servir|utilis|permet", s, re.I):
        return _clean_bullet(s)
    if category == "restriction" and re.search(r"interdit|limit|plafond|maximum|cession|rapatri|obligation", s, re.I):
        return _clean_bullet(s)
    return _clean_bullet(s)


# Règles dérivées des textes — ajoutées seulement si le passage source contient le motif.
_CONDITION_HINTS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"recettes?\s+d['']?export|provenant.{0,30}export", re.I), "Les recettes doivent provenir d'opérations d'exportation."),
    (re.compile(r"compte en devise|compte en devises|cr[ée]dit[ée]?e? sur|compte autoris", re.I), "Les devises doivent être créditées sur un compte autorisé."),
    (re.compile(r"2016[- ]?10|circulaire.{0,20}2016", re.I), "Leur utilisation doit respecter les dispositions de la Circulaire BCT n°2016-10."),
    (re.compile(r"domicili|d[ée]clar.{0,20}recettes", re.I), "Les recettes d'exportation doivent être domiciliées ou déclarées selon les modalités prévues."),
]

_USAGE_HINTS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"fournisseur.{0,30}[ée]tranger|paiement.{0,30}fournisseur", re.I), "Paiement des fournisseurs étrangers."),
    (re.compile(r"importation|paiement.{0,25}import", re.I), "Paiement des importations."),
    (re.compile(r"mission|voyage d.affaires|d[ée]penses professionnelles|frais professionnels", re.I), "Dépenses professionnelles autorisées."),
    (re.compile(r"investissement|participation|cr[ée]ation.{0,20}soci[ée]t[ée]", re.I), "Opérations d'investissement autorisées par la réglementation."),
    (re.compile(r"op[ée]ration.{0,30}autoris|autres op[ée]ration", re.I), "Autres opérations prévues par la réglementation des changes."),
]

_RESTRICTION_HINTS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"rapatri|rapatriement", re.I), "Une part des recettes peut être soumise à des obligations de rapatriement ou de cession."),
    (re.compile(r"d[ée]lai|au plus tard|dans un d[ée]lai", re.I), "Des délais de cession ou de rapatriement peuvent être imposés."),
    (re.compile(r"interdit|ne peut en aucun cas|exclu", re.I), "Certaines utilisations sont expressément exclues par la réglementation."),
]


def _apply_hint_rules(text: str, hints: List[Tuple[re.Pattern, str]]) -> List[str]:
    bullets: List[str] = []
    for pattern, bullet in hints:
        if pattern.search(text):
            bullets.append(bullet)
    return bullets


def _extract_literal_sentences(
    text: str,
    keywords: Sequence[str],
    *,
    reject_irrelevant: bool = True,
    reject_fn=None,
) -> RuleBuckets:
    buckets: RuleBuckets = {"conditions": [], "usages": [], "restrictions": []}
    reject_fn = reject_fn or _is_irrelevant_conservation_sentence
    for sentence in _split_sentences(text):
        if reject_irrelevant and reject_fn(sentence):
            continue
        if not _sentence_is_on_topic(sentence, keywords):
            continue
        norm = _normalize(sentence)
        if re.search(r"peut|autoris|utilis|servir|paiement|import|fournisseur|mission|invest", norm):
            buckets["usages"].append(_reformulate_sentence(sentence, "usage"))
        elif re.search(r"interdit|plafond|limite|rapatri|cession|obligation|maximum|%", norm):
            buckets["restrictions"].append(_reformulate_sentence(sentence, "restriction"))
        elif re.search(r"doit|devoir|tenu|oblig|condition|compte|recettes|export|cr[ée]dit", norm):
            buckets["conditions"].append(_reformulate_sentence(sentence, "condition"))
    for key in buckets:
        buckets[key] = _dedupe([b for b in buckets[key] if _is_usable_bullet(b)])
    return buckets


def extract_conservation_recettes_rules(
    text: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
    keywords: Optional[Sequence[str]] = None,
) -> RuleBuckets:
    """Extrait conditions / utilisations / restrictions pour conservation des devises export."""
    keywords = keywords or (
        "recettes", "export", "devise", "devises", "conserver", "conservation",
        "compte", "credit", "utilisation", "paiement", "import", "fournisseur",
        "rapatri", "cession", "plafond", "exportateur",
    )
    combined = text or ""
    if articles:
        for article in articles:
            combined += "\n" + (article.get("full_article_text") or article.get("chunk_text") or "")

    literal = _extract_literal_sentences(combined, keywords)
    conditions = _apply_hint_rules(combined, _CONDITION_HINTS) + literal["conditions"]
    usages = _apply_hint_rules(combined, _USAGE_HINTS) + literal["usages"]
    restrictions = _apply_hint_rules(combined, _RESTRICTION_HINTS) + literal["restrictions"]

    if re.search(r"25\s*%\s*|vingt[- ]?cinq\s+pour\s?cent", combined, re.I) and re.search(
        r"recettes.{0,30}export|exportateur", combined, re.I,
    ):
        restrictions.append(
            "L'allocation pour voyages d'affaires des exportateurs est plafonnée à 25 % "
            "des recettes d'exportation rapatriées, dans la limite annuelle prévue par la circulaire."
        )

    return {
        "conditions": _dedupe([c for c in conditions if _is_usable_bullet(c)]),
        "usages": _dedupe([u for u in usages if _is_usable_bullet(u)]),
        "restrictions": _dedupe([r for r in restrictions if _is_usable_bullet(r)]),
    }


def _infer_devise_label(question: str) -> str:
    q = (question or "").lower()
    if re.search(r"dollar|usd|\$", q):
        return "dollars américains"
    if re.search(r"euro", q):
        return "euros"
    return "devises étrangères"


def _is_irrelevant_paiement_fournisseur_sentence(sentence: str) -> bool:
    """Exclut les passages hors sujet (ouverture de compte, etc.) pour paiement fournisseur."""
    if not sentence.strip():
        return True
    if re.search(
        r"ouverture.{0,40}compte|"
        r"subordonn[ée]e.{0,30}approbation|"
        r"formule\s+[«\"]|"
        r"voyageur.{0,20}r[ée]sident|"
        r"exportateur.{0,30}conserver",
        sentence,
        re.I,
    ):
        return True
    if re.search(r"\bcompte\b", sentence, re.I) and not re.search(
        r"paiement|r[èe]glement|import|fournisseur|devise", sentence, re.I
    ):
        return True
    return False


def _is_relevant_paiement_condition(sentence: str) -> bool:
    if _is_irrelevant_paiement_fournisseur_sentence(sentence):
        return False
    if not re.search(
        r"paiement|r[èe]glement|reglement|import|fournisseur|devise|devises|"
        r"change|interm[ée]diaire|banque|facture|contrat|domiciliation",
        sentence,
        re.I,
    ):
        return False
    return _is_usable_bullet(sentence)


def extract_paiement_fournisseur_rules(
    text: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> RuleBuckets:
    """Extrait conditions / procédures depuis les textes pour paiement fournisseur import."""
    keywords = (
        "paiement", "import", "importation", "fournisseur", "devise", "devises",
        "règlement", "reglement", "intermédiaire", "intermediaire", "banque",
        "domiciliation", "facture", "contrat", "justificatif", "autorisation",
    )
    combined = text or ""
    if articles:
        for article in articles:
            combined += "\n" + (article.get("full_article_text") or article.get("chunk_text") or "")

    literal = _extract_literal_sentences(combined, keywords)
    conditions = _apply_hint_rules(combined, _CONDITION_HINTS) + literal["conditions"]
    conditions = [c for c in conditions if _is_relevant_paiement_condition(c)]
    procedures: List[str] = []
    if re.search(r"interm[ée]diaire\s+agr[ée]|banque", combined, re.I):
        procedures.append(
            "Effectuer le règlement par l'intermédiaire d'une banque ou d'un intermédiaire agréé."
        )
    if re.search(r"demande|d[ée]claration|domiciliation", combined, re.I):
        procedures.append(
            "Introduire la demande de règlement auprès de la banque ou de l'intermédiaire agréé compétent."
        )

    return {
        "conditions": _dedupe([c for c in conditions if _is_usable_bullet(c)]),
        "usages": [],
        "restrictions": _dedupe([r for r in literal["restrictions"] if _is_usable_bullet(r)]),
        "procedures": _dedupe(procedures),
    }


def build_paiement_fournisseur_intro(question: str, *, text: str = "") -> str:
    devise = _infer_devise_label(question)
    via_ia = bool(re.search(r"interm[ée]diaire\s+agr[ée]|banque", text, re.I))
    if re.search(r"puis[- ]?je|peut[- ]?on", question, re.I):
        intro = (
            f"Oui, le règlement d'un fournisseur étranger en {devise} est possible lorsque "
            "l'opération d'importation respecte la réglementation des changes"
        )
        if via_ia:
            intro += " et est effectuée par l'intermédiaire d'une banque ou d'un intermédiaire agréé."
        else:
            intro += "."
        return intro
    return (
        f"Le règlement d'un fournisseur étranger en {devise} est encadré par "
        "la réglementation des changes applicable aux importations."
    )


def build_paiement_fournisseur_limites(text: str) -> List[str]:
    """Indique les lacunes des textes retrouvés (sans inventer de règles)."""
    limites: List[str] = []
    if not re.search(
        r"choix.{0,40}devise|devise.{0,40}paiement|monnaie.{0,30}r[èe]glement|"
        r"dollar|euro|devise\s+[ée]trang",
        text,
        re.I,
    ):
        limites.append(
            "Les textes juridiques retrouvés ne précisent pas davantage "
            "les modalités de choix de la devise de paiement."
        )
    if not re.search(r"plafond|montant\s+maximum|limite.{0,20}montant", text, re.I):
        limites.append(
            "Les textes juridiques retrouvés ne précisent pas de plafond "
            "applicable à ce type de paiement."
        )
    if not re.search(r"autorisation|agr[ée]ment|accord\s+pr[ée]alable", text, re.I):
        limites.append(
            "Les textes juridiques retrouvés ne mentionnent pas d'autorisation "
            "préalable spécifique pour cette opération."
        )
    return limites


_IMPORT_EQUIPMENT_IRRELEVANT = re.compile(
    r"(?:"
    r"valeurs?\s+mobili[èe]res|parts?\s+sociales|"
    r"soci[ée]t[ée]s?\s+[ée]tablies\s+en\s+tunisie|"
    r"acquisition\s+de\s+valeurs|"
    r"investissement\s+(?:[àa]\s+l['']?[ée]tranger|hors\s+tunisie)|"
    r"prise\s+de\s+participation|cr[ée]ation\s+de\s+soci[ée]t[ée]|"
    r"est\s+abrog[ée]e\s+et\s+remplac[ée]e|"
    r"figurant\s+en\s+l['']annexe\s+[àa]\s+la\s+pr[ée]sente|"
    r"produits?\s+non\s+prioritaires|"
    r"^\d+[°\)]\s"
    r")",
    re.I,
)

_IMPORT_EQUIPMENT_ANSWER_RE = re.compile(
    r"(?:"
    r"import(?:ation|ateur)?|importer|"
    r"financement.{0,40}import|"
    r"[ée]quipement|machine|mat[ée]riel|biens?\s+d['']?equipement|"
    r"domiciliation|d[ée]claration\s+douani[èe]re|\bdouane\b|"
    r"interm[ée]diaire\s+agr[ée]|"
    r"r[èe]glement.{0,40}(?:import|fournisseur|[ée]tranger)|"
    r"lettre\s+de\s+cr[ée]dit|remise\s+documentaire|"
    r"commerce\s+ext[ée]rieur|biens?\s+d['']?equipement"
    r")",
    re.I,
)


def _is_irrelevant_import_equipment_sentence(sentence: str) -> bool:
    """Exclut les phrases hors sujet à l'intérieur d'un chunk import."""
    if not sentence.strip():
        return True
    if re.search(r"march[ée]s\s+publics", sentence, re.I):
        if not re.search(r"machine|[ée]quipement\s+industriel|mat[ée]riel\s+industriel", sentence, re.I):
            return True
    if sentence.count(" - ") >= 2 or re.search(r"^\s*[-–•]\s", sentence.strip()):
        return True
    if _is_irrelevant_paiement_fournisseur_sentence(sentence):
        return True
    if _IMPORT_EQUIPMENT_IRRELEVANT.search(sentence):
        return True
    if re.search(r"abrog[ée]e|remplac[ée]e par la liste", sentence, re.I):
        if not re.search(r"[ée]quipement|machine|mat[ée]riel|biens?\s+d['']?equipement", sentence, re.I):
            return True
    return False


def sentence_answers_import_equipment_question(sentence: str, question: str = "") -> bool:
    """True si la phrase répond directement à une question d'import d'équipement."""
    if _is_irrelevant_import_equipment_sentence(sentence):
        return False

    # Dispositions d'un autre domaine (investissement, titres, sociétés) sans lien import.
    if re.search(
        r"investissement|valeurs?\s+mobili|parts?\s+sociales|participation|"
        r"cr[ée]ation\s+de\s+soci[ée]t[ée]",
        sentence,
        re.I,
    ):
        if not re.search(
            r"import|financement.{0,40}import|[ée]quipement|machine|mat[ée]riel|biens?\s+d['']?equipement",
            sentence,
            re.I,
        ):
            return False

    if not _IMPORT_EQUIPMENT_ANSWER_RE.search(sentence):
        return False

    # « Autorisation » seule, sans lien avec l'import dans la même phrase.
    if re.search(r"autorisation|agr[ée]ment", sentence, re.I):
        if not re.search(
            r"import|financement|domicili|douane|r[èe]glement|commerce\s+ext|[ée]quipement|machine",
            sentence,
            re.I,
        ):
            return False

    return len(sentence.strip()) >= 20


def select_sentences_for_import_question(text: str, question: str = "") -> List[str]:
    """Étape intermédiaire : quelles phrases du texte répondent à la question ?"""
    return [
        s for s in _split_sentences(text or "")
        if sentence_answers_import_equipment_question(s, question)
    ]


def filter_text_by_import_question(text: str, question: str = "") -> str:
    """Ne conserve que les phrases pertinentes pour la question d'import."""
    return " ".join(select_sentences_for_import_question(text, question))


def text_covers_import_equipment_question(text: str, question: str = "") -> bool:
    """Vérifie qu'au moins une phrase du texte répond à la question d'import."""
    return bool(filter_text_by_import_question(text, question).strip())


def extract_import_equipment_rules(
    text: str,
    question: str = "",
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> RuleBuckets:
    """Extrait conditions / procédures — uniquement depuis les phrases qui répondent à la question."""
    combined = text or ""
    if articles:
        for article in articles:
            combined += "\n" + (article.get("full_article_text") or article.get("chunk_text") or "")

    relevant_sentences = select_sentences_for_import_question(combined, question)
    focused = " ".join(relevant_sentences)

    conditions: List[str] = []
    procedures: List[str] = []
    restrictions: List[str] = []

    for sentence in relevant_sentences:
        if re.search(r"interm[ée]diaire\s+agr[ée]|banque", sentence, re.I):
            bullet = "Le règlement est effectué par une banque ou un intermédiaire agréé."
            if bullet not in conditions:
                conditions.append(bullet)
            proc = "Effectuer le règlement par l'intermédiaire d'une banque ou d'un intermédiaire agréé."
            if proc not in procedures:
                procedures.append(proc)
        if re.search(r"domiciliation|d[ée]claration\s+douani[èe]re", sentence, re.I):
            bullet = "Respecter les obligations de domiciliation ou de déclaration douanière."
            if bullet not in conditions:
                conditions.append(bullet)
            proc = "Introduire la demande ou la déclaration auprès de la banque ou des services compétents."
            if proc not in procedures:
                procedures.append(proc)
        if re.search(r"financement.{0,40}import", sentence, re.I):
            bullet = (
                "Le financement de l'importation est soumis aux conditions "
                "prévues par les textes des changes."
            )
            if bullet not in conditions:
                conditions.append(bullet)
        if re.search(r"facture|contrat|justificatif", sentence, re.I):
            bullet = "Fournir les justificatifs commerciaux exigés (facture, contrat, etc.)."
            if bullet not in conditions:
                conditions.append(bullet)
        if re.search(r"interdit|plafond|limite|restriction", sentence, re.I):
            bullet = _clean_bullet(sentence)
            if _is_usable_bullet(bullet) and bullet not in restrictions:
                restrictions.append(bullet)

    return {
        "conditions": _dedupe([c for c in conditions if _is_usable_bullet(c)])[:5],
        "usages": [],
        "restrictions": _dedupe(restrictions)[:3],
        "procedures": _dedupe(procedures)[:3],
    }


def build_conservation_intro(question: str, rules: RuleBuckets) -> str:
    if re.search(r"puis[- ]?je|peut[- ]?on", question, re.I):
        return (
            "Oui. Un exportateur peut conserver tout ou partie des devises provenant "
            "de ses exportations dans les conditions prévues par la réglementation des changes."
        )
    return (
        "Un exportateur peut conserver tout ou partie des devises provenant "
        "de ses exportations dans les conditions prévues par la réglementation des changes."
    )


_EXCHANGE_VAGUE_RE = re.compile(
    r"(?:"
    r"[êe]tre\s+[ée]ligible\s+selon|"
    r"fournir\s+les\s+justificatifs\s+exig[ée]s|"
    r"pr[ée]sent(er)?\s+les\s+pi[èe]ces\s+justificatives|"
    r"d[ée]poser\s+une\s+demande\s+aupr[èe]s|"
    r"la\s+banque\s+v[ée]rifie\s+la\s+conformit[ée]|"
    r"respecter\s+les\s+conditions\s+pr[ée]vues\s+par\s+la\s+circulaire|"
    r"limit[ée]e\s+aux\s+op[ée]rations\s+autoris[ée]es\s+par\s+la\s+r[ée]glementation|"
    r"certaines\s+op[ée]rations\s+peuvent\s+[êe]tre\s+soumises"
    r")",
    re.I,
)


def is_exchange_vague_bullet(text: str) -> bool:
    return _is_vague_bullet(text) or bool(_EXCHANGE_VAGUE_RE.search(text or ""))


def is_who_can_question(question: str) -> bool:
    """Question du type « Qui peut… ? » / « Quels sont les bénéficiaires… ? »."""
    return bool(
        re.search(
            r"\bqui\s+(?:peut|peuvent)\b|"
            r"\bquels?\s+(?:sont\s+)?(?:les\s+)?(?:b[ée]n[ée]ficiaires|personnes|titulaires|"
            r"cat[ée]gories|r[ée]sidents)\b|"
            r"\bquelles?\s+(?:personnes|cat[ée]gories)\b",
            question or "",
            re.I,
        )
    )


def is_compte_devises_eligibility_question(question: str) -> bool:
    """Question oui/non sur l'éligibilité à un compte en devises (≠ liste des bénéficiaires)."""
    if is_who_can_question(question):
        return False
    return bool(
        re.search(
            r"puis[- ]?je|peut[- ]?on|peuvent[- ]?ils|peut[- ]?il|peuvent[- ]?elles|"
            r"est[- ]?ce\s+(?:que|possible)|ai[- ]?je\s+le\s+droit|"
            r"peuvent[- ]?ils\s+ouvrir|peut[- ]?on\s+ouvrir",
            question or "",
            re.I,
        )
    )


_IRRELEVANT_COMPTE_DEVISES_RE = re.compile(
    r"(?:"
    r"autorisation d.?exportation de devises|billets de banque|formules? «[abc]»|"
    r"cession obligatoire.{0,40}banque centrale|"
    r"exportation de devises sous forme|"
    r"conditions de cr[ée]dit et de d[ée]bit des comptes professionnels|"
    r"comptes professionnels sont ouverts sur les livres des\.?$|"
    r"prestataires de services sont ouverts|"
    r"voyageur.{0,20}r[ée]sident|"
    r"allocation touristique|"
    r"[ée]conomies sur salaires"
    r")",
    re.I,
)


def _is_irrelevant_compte_devises_sentence(sentence: str, *, tre: bool = False) -> bool:
    if not sentence.strip():
        return True
    if _IRRELEVANT_WHO_CAN_RE.search(sentence):
        return True
    if _IRRELEVANT_COMPTE_DEVISES_RE.search(sentence):
        return True
    if sentence.count(" - ") >= 2:
        return True
    if tre:
        from knowledge.person_type_extraction import chunk_mentions_startup, chunk_mentions_tre_abroad

        if chunk_mentions_startup(sentence) and not chunk_mentions_tre_abroad(sentence):
            return True
        if re.search(r"comptes professionnels|compte startup", sentence, re.I):
            if not chunk_mentions_tre_abroad(sentence):
                return True
    return False


def _filter_compte_devises_text_for_tre(text: str) -> str:
    from knowledge.person_type_extraction import chunk_mentions_tre_abroad

    kept: List[str] = []
    for sentence in _split_sentences(text):
        if _is_irrelevant_compte_devises_sentence(sentence, tre=True):
            continue
        if (
            chunk_mentions_tre_abroad(sentence)
            or re.search(
                r"non[- ]?r[ée]sident|compte.{0,30}devise|ouverture.{0,30}compte|"
                r"interm[ée]diaire\s+agr[ée]|justificatif|demande d.?ouverture",
                sentence,
                re.I,
            )
        ):
            kept.append(sentence)
    return " ".join(kept) if kept else text


def _extract_compte_devises_rules_tre(
    combined: str,
    question: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, List[str]]:
    """Synthèse structurée compte en devises pour une question TRE (sans bruit startup)."""
    focused = _filter_compte_devises_text_for_tre(combined)
    conditions: List[str] = []
    procedures: List[str] = []

    if re.search(r"interm[ée]diaire\s+agr[ée]|banque", focused, re.I):
        conditions.append("Ouvrir le compte auprès d'une banque intermédiaire agréée.")
        procedures.append(
            "Adresser la demande d'ouverture à l'intermédiaire agréé compétent."
        )
    if re.search(r"justificatif|pi[èe]ce|d[ée]cision|copie|pr[ée]senter", focused, re.I):
        conditions.append(
            "Fournir les pièces justificatives exigées à l'appui de la demande d'ouverture."
        )
    if re.search(r"[ée]ligib|r[ée]gime|titulaire|b[ée]n[ée]ficiaire", focused, re.I):
        conditions.append("Être éligible au régime prévu par les circulaires BCT applicables.")
    if re.search(r"fonctionnement|utilisation|r[èe]gles", focused, re.I):
        conditions.append(
            "Respecter les règles de fonctionnement des comptes en devises fixées par la BCT."
        )

    if not conditions:
        conditions.append(
            "Respecter les conditions d'ouverture et de fonctionnement prévues par le "
            "Code des changes et les circulaires de la Banque Centrale."
        )

    return {
        "beneficiaries": [],
        "conditions": _dedupe(conditions)[:4],
        "restrictions": [],
        "procedures": _dedupe(procedures)[:3],
        "usage": [],
    }


_BENEFICIARY_CANONICAL: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"personnes?\s+physiques?\s+non[- ]?r[ée]sidentes?", re.I), "Personnes physiques non-résidentes"),
    (re.compile(r"personnes?\s+morales?\s+non[- ]?r[ée]sidentes?", re.I), "Personnes morales non-résidentes"),
    (
        re.compile(r"tunisiens?\s+r[ée]sidant\s+[àa]\s+l['']?[ée]tranger", re.I),
        "Tunisiens résidant à l'étranger",
    ),
    (
        re.compile(r"r[ée]sidents?\s+en\s+tunisie\s+autoris[ée]s?", re.I),
        "Résidents en Tunisie autorisés par la réglementation",
    ),
    (re.compile(r"exportateurs?\s+(?:r[ée]sidant|domicili[ée]s?)", re.I), "Exportateurs"),
    (re.compile(r"importateurs?", re.I), "Importateurs"),
    (re.compile(r"entreprises?\s+mixtes?", re.I), "Entreprises mixtes"),
    (re.compile(r"filiales?\s+de\s+soci[ée]t[ée]s?\s+[ée]trang[èe]res?", re.I), "Filiales de sociétés étrangères"),
    (re.compile(r"personnes?\s+morales?\s+r[ée]sidant\s+en\s+tunisie", re.I), "Personnes morales résidentes en Tunisie"),
    (re.compile(r"personnes?\s+physiques?\s+r[ée]sidant\s+en\s+tunisie", re.I), "Personnes physiques résidentes en Tunisie"),
]

_BENEFICIARY_OPENING_HINTS: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"soci[ée]t[ée].{0,40}r[ée]sidente.{0,80}label.{0,30}startup.{0,80}(?:peut|ouvrir)",
            re.I | re.S,
        ),
        "Sociétés résidentes labelisées « startup »",
    ),
    (
        re.compile(
            r"comptes professionnels sont ouverts.{0,200}personne physique.{0,120}personne morale",
            re.I | re.S,
        ),
        "Personnes physiques résidentes en Tunisie et personnes morales tunisiennes ou étrangères "
        "(comptes professionnels en devises)",
    ),
    (
        re.compile(
            r"prestataires de services sont ouverts.{0,350}personne physique.{0,200}services",
            re.I | re.S,
        ),
        "Personnes physiques résidentes en Tunisie ayant des recettes de services exportés "
        "(comptes prestataires de services en devises)",
    ),
]

_OPENING_ELIGIBILITY_RE = re.compile(
    r"peut.{0,80}ouvrir|se faire ouvrir|sont ouverts.{0,50}par|peuvent ouvrir|"
    r"autoris[ée].{0,40}ouvrir|titulaires?|b[ée]n[ée]ficiaires?",
    re.I,
)

_IRRELEVANT_WHO_CAN_RE = re.compile(
    r"d[ée]bit|exportation de devises|billets de banque|cession obligatoire|"
    r"num[ée]ro du compte|autorisation d.?export|allocation touristique|"
    r"[ée]conomies sur salaires|frais de s[ée]jour des [ée]quipes sportives|"
    r"peut [êe]tre d[ée]bit[ée]|conditions de cr[ée]dit et de d[ée]bit",
    re.I,
)

_GARBAGE_BULLET_RE = re.compile(
    r"^(?:\-|\(|au profit d.?un|num[ée]ro du compte|[a-z]\)|Condition\s*:\s*[\-–d])|"
    r"^Condition\s*:\s*d[ée]termine|"
    r"avec un\.?$|log[ée]s dans des comptes$|sont fix[ée]es par circulaire\.?$|"
    r"autorisation d.?exportation de devises|"
    r"comptes professionnels sont ouverts sur les livres des\.?$|"
    r"billets de banque [ée]trangers",
    re.I,
)


def _is_garbage_exchange_bullet(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 20:
        return True
    if _GARBAGE_BULLET_RE.search(t):
        return True
    if t.count("(") != t.count(")"):
        return True
    if re.search(
        r"\b(?:comptes|compte)\s+(?:professionnels|sp[ée]ciaux)\s+sont\s+ouverts\s+sur\s+les\s+livres\s+des\.?$",
        t,
        re.I,
    ):
        return True
    return False


def _beneficiary_from_opening_sentence(sentence: str) -> Optional[str]:
    s = re.sub(r"\s+", " ", sentence.strip())
    if _IRRELEVANT_WHO_CAN_RE.search(s):
        return None
    if not _OPENING_ELIGIBILITY_RE.search(s):
        return None
    if not re.search(r"compte|devise", s, re.I):
        return None

    for pattern, label in _BENEFICIARY_CANONICAL:
        if pattern.search(s):
            return label

    m = re.search(
        r"^(Toute(?:s)?\s+(?:personne|soci[ée]t[ée]).+?)"
        r"(?:,|\s+ayant|\s+peut|\s+peuvent|\s+se faire|\s+sont)",
        s,
        re.I,
    )
    if m:
        subj = m.group(1).strip(" ,;")
        bullet = _clean_bullet(subj, max_len=120)
        if not _is_garbage_exchange_bullet(bullet) and not is_exchange_vague_bullet(bullet):
            return bullet

    m = re.search(
        r"ouvert(?:s|es)?\s+(?:sur\s+.+?\s+)?par\s+(.+?)"
        r"(?:\.|,|\s+ayant|\s+Les conditions|\s+ce,|\s+et ce,)",
        s,
        re.I,
    )
    if m:
        subj = m.group(1).strip(" ,;")
        if len(subj) >= 15:
            bullet = _clean_bullet(subj, max_len=130)
            if not _is_garbage_exchange_bullet(bullet):
                return bullet

    label = _beneficiary_from_sentence(s)
    if label and not _is_garbage_exchange_bullet(label):
        return label
    return None


def _beneficiary_from_sentence(sentence: str) -> Optional[str]:
    s = re.sub(r"\s+", " ", sentence.strip())
    for pattern, label in _BENEFICIARY_CANONICAL:
        if pattern.search(s):
            return label
    if not re.search(r"compte|devise|titulaire|b[ée]n[ée]ficiaire|ouverture", s, re.I):
        return None
    if re.search(r"non[- ]?r[ée]sident|personne\s+physique|personne\s+morale|r[ée]sidant", s, re.I):
        cleaned = _clean_bullet(s, max_len=140)
        if is_exchange_vague_bullet(cleaned):
            return None
        return cleaned
    return None


def extract_beneficiaries_from_text(text: str, *, who_can: bool = False) -> List[str]:
    """Liste des bénéficiaires explicitement mentionnés dans les extraits."""
    combined = text or ""
    beneficiaries: List[str] = []

    for pattern, label in _BENEFICIARY_OPENING_HINTS:
        if pattern.search(combined):
            beneficiaries.append(label)

    for pattern, label in _BENEFICIARY_CANONICAL:
        if pattern.search(combined):
            beneficiaries.append(label)

    for sentence in _split_sentences(combined):
        if who_can and _IRRELEVANT_WHO_CAN_RE.search(sentence):
            continue
        label = (
            _beneficiary_from_opening_sentence(sentence)
            if who_can
            else _beneficiary_from_sentence(sentence)
        )
        if label:
            beneficiaries.append(label)

    cleaned = [
        b for b in beneficiaries
        if b and not is_exchange_vague_bullet(b) and not _is_garbage_exchange_bullet(b)
    ]
    if any("startup" in b.casefold() for b in cleaned):
        cleaned = [b for b in cleaned if not re.fullmatch(r"Toute société résidente\.?", b, re.I)]
    return _dedupe(cleaned)


def extract_compte_devises_rules(
    text: str,
    *,
    articles: Optional[List[Dict[str, Any]]] = None,
    question: str = "",
) -> Dict[str, List[str]]:
    """Extraction stricte depuis les textes — sans formulations génériques inventées."""
    from knowledge.person_type_extraction import (
        filter_articles_for_person_type,
        is_tre_person_question,
    )

    if articles and is_tre_person_question(question):
        articles = filter_articles_for_person_type(articles, "TRE")

    combined = text or ""
    if articles:
        for article in articles:
            combined += "\n" + (article.get("full_article_text") or article.get("chunk_text") or "")

    who_can = is_who_can_question(question)
    tre = is_tre_person_question(question)

    if tre and is_compte_devises_eligibility_question(question):
        return _extract_compte_devises_rules_tre(combined, question, articles=articles)

    beneficiaries = extract_beneficiaries_from_text(combined, who_can=who_can)
    if tre and not who_can:
        beneficiaries = [
            b for b in beneficiaries
            if re.search(r"étranger|etranger|non[- ]?résident|non[- ]?resident|\btre\b", b, re.I)
        ]
    if who_can:
        return {
            "beneficiaries": beneficiaries,
            "conditions": [],
            "restrictions": [],
            "procedures": [],
            "usage": [],
        }

    keywords = (
        "compte", "devise", "devises", "ouverture", "titulaire", "bénéficiaire",
        "non-résident", "non resident", "résident", "resident", "intermédiaire",
        "justificatif", "demande", "utilisation", "opération",
    )
    reject_fn = lambda s: _is_irrelevant_compte_devises_sentence(s, tre=tre)
    literal = _extract_literal_sentences(
        combined, keywords, reject_fn=reject_fn,
    )

    conditions = [c for c in literal["conditions"] if not is_exchange_vague_bullet(c) and not _is_garbage_exchange_bullet(c)]
    restrictions = [r for r in literal["restrictions"] if not is_exchange_vague_bullet(r) and not _is_garbage_exchange_bullet(r)]
    usages = [u for u in literal["usages"] if not is_exchange_vague_bullet(u) and not _is_garbage_exchange_bullet(u)]

    procedures: List[str] = []
    for sentence in _split_sentences(combined):
        if not re.search(r"compte|devise|ouverture", sentence, re.I):
            continue
        if _IRRELEVANT_WHO_CAN_RE.search(sentence):
            continue
        if re.search(r"demande|introduire|d[ée]poser|pr[ée]senter|instruction", sentence, re.I):
            bullet = _clean_bullet(sentence, max_len=160)
            if not is_exchange_vague_bullet(bullet) and not _is_garbage_exchange_bullet(bullet):
                procedures.append(bullet)

    if re.search(r"justificatif|pi[èe]ces?\s+justificatives?|d[ée]cision du ministre|copie de", combined, re.I):
        for sentence in _split_sentences(combined):
            if re.search(r"justificatif|pi[èe]ce|d[ée]cision du ministre|copie de", sentence, re.I):
                bullet = _clean_bullet(sentence, max_len=160)
                if not is_exchange_vague_bullet(bullet) and not _is_garbage_exchange_bullet(bullet):
                    conditions.append(bullet)

    return {
        "beneficiaries": beneficiaries,
        "conditions": _dedupe(conditions),
        "restrictions": _dedupe(restrictions),
        "procedures": _dedupe(procedures),
        "usage": _dedupe(usages),
    }


def compte_devises_missing_notes(text: str, question: str) -> List[str]:
    """Indique ce que les textes ne précisent pas (sans inventer)."""
    notes: List[str] = []
    combined = text or ""
    if not (is_who_can_question(question) or re.search(r"ouvrir\s+(?:un\s+)?compte", question, re.I)):
        return notes

    if not re.search(
        r"justificatif|pi[èe]ce\s+justificative|dossier\s+justificatif|d[ée]cision du ministre|copie de",
        combined,
        re.I,
    ):
        notes.append("Les textes retrouvés ne précisent pas les pièces justificatives à fournir.")
    if not re.search(r"demande d.?ouverture|introduire|d[ée]poser|proc[ée]dure", combined, re.I):
        notes.append("Les textes retrouvés ne décrivent pas la procédure d'ouverture du compte.")
    return _dedupe(notes)


def build_compte_devises_intro(question: str, *, beneficiaries: List[str], text: str) -> str:
    from knowledge.person_type_extraction import is_tre_person_question

    if is_tre_person_question(question) and is_compte_devises_eligibility_question(question):
        if re.search(
            r"compte|devise|ouvrir|interm[ée]diaire|non[- ]?r[ée]sident|"
            r"r[ée]sidant\s+[àa]\s+l['']?[ée]tranger|\btre\b",
            text,
            re.I,
        ):
            return (
                "Oui. Les Tunisiens résidant à l'étranger peuvent ouvrir un compte en devises "
                "lorsque les conditions prévues par le Code des changes et les circulaires "
                "de la Banque Centrale sont remplies."
            )
        return (
            "Les textes retrouvés encadrent l'ouverture d'un compte en devises pour les "
            "Tunisiens résidant à l'étranger, sans préciser clairement l'éligibilité "
            "dans les extraits disponibles."
        )

    if is_who_can_question(question):
        if beneficiaries:
            return (
                "Les personnes ou catégories suivantes peuvent ouvrir un compte en devises, "
                "selon les textes retrouvés :"
            )
        return (
            "Les textes retrouvés ne listent pas explicitement toutes les catégories de bénéficiaires "
            "pour l'ouverture d'un compte en devises."
        )
    if is_compte_devises_eligibility_question(question):
        if beneficiaries:
            return (
                "Oui. L'ouverture d'un compte en devises est prévue pour certaines catégories "
                "de bénéficiaires identifiées dans les textes retrouvés."
            )
        return (
            "Les textes retrouvés encadrent l'ouverture d'un compte en devises sans préciser "
            "clairement l'éligibilité dans les extraits disponibles."
        )
    if beneficiaries:
        return "Voici les catégories de titulaires mentionnées dans les textes retrouvés pour un compte en devises."
    return "Voici ce que précisent les textes retrouvés concernant le compte en devises."


__all__ = [
    "extract_conservation_recettes_rules",
    "build_conservation_intro",
    "extract_paiement_fournisseur_rules",
    "build_paiement_fournisseur_intro",
    "build_paiement_fournisseur_limites",
    "extract_import_equipment_rules",
    "filter_text_by_import_question",
    "text_covers_import_equipment_question",
    "select_sentences_for_import_question",
    "sentence_answers_import_equipment_question",
    "extract_compte_devises_rules",
    "extract_beneficiaries_from_text",
    "build_compte_devises_intro",
    "compte_devises_missing_notes",
    "is_compte_devises_eligibility_question",
    "is_who_can_question",
    "is_who_can_question",
    "is_exchange_vague_bullet",
    "_is_irrelevant_conservation_sentence",
    "_is_irrelevant_paiement_fournisseur_sentence",
    "_is_irrelevant_import_equipment_sentence",
]
