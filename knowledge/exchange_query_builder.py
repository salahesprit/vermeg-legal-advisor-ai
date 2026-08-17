"""Query Builder — enrichissement de requête pour le retrieval droit des changes."""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Tuple

from knowledge.exchange_topics import detect_question_topic, is_comparaison_comptes_devise_convertible
from knowledge.person_type_extraction import ABROAD_LOCATION_RE

_PROFILE_IDS = frozenset(
    {
        "tre_resident_etranger",
        "compte_devises",
        "exportation",
        "importation",
        "investissements_etranger",
        "allocation_etudes",
        "allocation_touristique",
    }
)

# (theme_id, pattern_regex, mots-clés juridiques à ajouter)
# Les motifs s'appliquent sur le texte normalisé (sans accents, espaces réduits).
_EXCHANGE_QUERY_PROFILES: List[Tuple[str, re.Pattern, Tuple[str, ...]]] = [
    (
        "conservation_recettes_export",
        re.compile(
            r"(?:"
            r"\bconserver|\bconservation|\bgarder|\bretenir"
            r").{0,60}(?:devise|devises|export)|"
            r"(?:devise|devises).{0,60}(?:export|recettes)",
            re.IGNORECASE,
        ),
        (
            "conservation de devises",
            "recettes d'exportation",
            "exportateur",
            "compte en devises",
            "rapatriement",
            "cession de devises",
            "utilisation autorisée",
            "paiement fournisseur étranger",
            "importation",
            "circulaire 2016-10",
            "Code des changes",
        ),
    ),
    (
        "tre_resident_etranger",
        re.compile(
            r"(?:"
            r"\btre\b|"
            rf"tunisi?en(?:ne)?s?\s+resid(?:ent|ant|e)?(?:s)?\s+{ABROAD_LOCATION_RE}|"
            rf"resid(?:ent|ant|e)?(?:s)?\s+{ABROAD_LOCATION_RE}|"
            r"\bdiaspora\b|"
            r"expatrie(?:e|s)?|"
            r"retour\s+definitif|"
            r"non[- ]?resident\s+tunisien|"
            r"tunisien(?:ne)?s?\s+non[- ]?resident"
            r")",
            re.IGNORECASE,
        ),
        (
            "TRE",
            "tunisien résident à l'étranger",
            "non-résident",
            "compte en devises",
            "compte spécial",
            "transfert",
            "importation",
            "franchise douanière",
            "retour définitif",
            "investissement",
            "avantages",
            "change",
        ),
    ),
    (
        "compte_devises",
        re.compile(
            r"(?:"
            r"compte\s+(?:en\s+)?devise|"
            r"ouvrir\s+(?:un\s+)?compte"
            r")",
            re.IGNORECASE,
        ),
        (
            "compte en devises",
            "compte convertible",
            "intermédiaire agréé",
            "BCT",
            "ouverture de compte",
            "résident",
            "non résident",
            "devises",
            "circulaire 2019-01",
        ),
    ),
    (
        "exportation",
        re.compile(
            r"(?:"
            r"exportateur|exportateurs|exportation|\bexport\b|"
            r"recettes?\s+d'?export|"
            r"conserver\s+(?:les\s+)?devise|"
            r"paiement\s+(?:recu|recu)\s+en\s+(?:dollar|devise|euro)"
            r")",
            re.IGNORECASE,
        ),
        (
            "exportation",
            "recettes d'exportation",
            "paiement étranger",
            "rapatriement",
            "cession de devises",
            "encaissement",
            "commerce extérieur",
        ),
    ),
    (
        "importation",
        re.compile(
            r"(?:"
            r"\bimporter\b|\bimport(?:ation|ateur)\b|\bimport\b|"
            r"machine\s+industrielle|equipement\s+industriel|materiel\s+industriel|"
            r"equipement\s+de\s+production|bien\s+d'?equipement|"
            r"payer\s+(?:un\s+)?fournisseur|"
            r"paiement\s+fournisseur"
            r")",
            re.IGNORECASE,
        ),
        (
            "importation",
            "importation équipement industriel",
            "bien d'équipement",
            "équipement de production",
            "matériel industriel",
            "importation investissement",
            "paiement fournisseur",
            "transfert",
            "commerce extérieur",
            "intermédiaire agréé",
            "règlement importation",
            "domiciliation",
            "lettre de crédit",
            "remise documentaire",
            "Code des changes",
        ),
    ),
    (
        "investissements_etranger",
        re.compile(
            r"(?:"
            r"investissement\s+a\s+l'?etranger|"
            r"investissement\s+etranger|"
            r"investir\s+a\s+l'?etranger|"
            r"creation\s+(?:de\s+)?societe\s+a\s+l'?etranger|"
            r"prise\s+de\s+participation|"
            r"transfert\s+de\s+capitaux|"
            r"investissement\s+hors\s+tunisie"
            r")",
            re.IGNORECASE,
        ),
        (
            "investissement étranger",
            "prise de participation",
            "création société",
            "transfert de capitaux",
            "investissement hors Tunisie",
            "change",
            "autorisation",
            "BCT",
        ),
    ),
    (
        "allocation_etudes",
        re.compile(
            r"(?:"
            r"etudiant|etudes?\s+a\s+l'?etranger|"
            r"allocation\s+etudes?|"
            r"frais\s+de\s+scolarite"
            r")",
            re.IGNORECASE,
        ),
        (
            "étudiant",
            "études",
            "allocation",
            "transfert",
            "frais de scolarité",
            "étranger",
            "circulaire 2023-03",
        ),
    ),
    (
        "allocation_touristique",
        re.compile(
            r"(?:"
            r"voyage|voyager|sejour|"
            r"allocation\s+touristique|"
            r"allocation\s+voyage|"
            r"tourisme"
            r")",
            re.IGNORECASE,
        ),
        (
            "allocation touristique",
            "voyage",
            "séjour",
            "devises",
            "change",
            "tourisme",
        ),
    ),
]

_TOPIC_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "recettes_exportation": (
        "recettes d'exportation", "exportation", "rapatriement", "cession de devises",
    ),
    "rapatriement_recettes": ("rapatriement", "recettes d'exportation", "devises"),
    "transferts": ("transfert", "virement étranger", "change", "BCT"),
    "paiement_international": ("paiement international", "transfert", "importation"),
    "intermediaire_agree": ("intermédiaire agréé", "BCT", "banque"),
    "autorisation_bct": ("autorisation BCT", "Banque Centrale", "change"),
    "compte_dinars_convertibles": ("compte convertible", "dinars convertibles"),
    "comparaison_comptes_devise_convertible": (
        "compte en devises",
        "compte en dinars convertibles",
        "différence",
        "nature",
        "utilisation",
        "convertibilité",
        "circulaire 2019-01",
        "BCT",
    ),
    "conservation_recettes_export": (
        "conservation de devises",
        "recettes d'exportation",
        "exportateur",
        "compte en devises",
        "rapatriement",
        "cession",
        "paiement fournisseur",
        "importation",
        "circulaire 2016-10",
    ),
    "general": ("change", "devises", "Code des changes", "BCT"),
}


def _normalize_token(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text).strip()


def _normalize_for_match(text: str) -> str:
    """Texte accent-insensible, prêt pour les motifs (l'étranger → l'etranger)."""
    normalized = _normalize_token(text)
    normalized = re.sub(r"\bl\s*['']?\s*", "l'", normalized)
    return normalized


def _match_exchange_profile(question: str) -> str | None:
    from knowledge.person_type_extraction import is_resident_in_tunisia

    if is_comparaison_comptes_devise_convertible(question):
        return "comparaison_comptes_devise_convertible"
    normalized = _normalize_for_match(question)
    for theme_id, pattern, _ in _EXCHANGE_QUERY_PROFILES:
        if theme_id == "tre_resident_etranger" and is_resident_in_tunisia(question):
            continue
        if pattern.search(normalized):
            return theme_id
    return None


def matches_exchange_profile(question: str) -> bool:
    """True si la question correspond à un profil juridique changes explicite."""
    return _match_exchange_profile(question) is not None


_IMPORT_EQUIPMENT_RE = re.compile(
    r"(?:"
    r"\bimporter\b|\bimport(?:ation|ateur)\b|"
    r"machine\s+industrielle|equipement\s+industriel|materiel\s+industriel|"
    r"equipement\s+de\s+production|bien\s+d'?equipement"
    r")",
    re.IGNORECASE,
)


def is_import_equipment_question(question: str) -> bool:
    """True si la question porte sur l'importation de matériel / équipement industriel."""
    return bool(_IMPORT_EQUIPMENT_RE.search(_normalize_for_match(question)))


def detect_exchange_theme(question: str) -> str:
    """Identifie le thème juridique changes le plus probable."""
    profile = _match_exchange_profile(question)
    if profile:
        return profile
    return detect_question_topic(question or "")


def _keywords_for_theme(theme_id: str) -> Tuple[str, ...]:
    for tid, _, keywords in _EXCHANGE_QUERY_PROFILES:
        if tid == theme_id:
            return keywords
    return _TOPIC_KEYWORDS.get(theme_id, _TOPIC_KEYWORDS["general"])


def build_exchange_query(user_question: str) -> str:
    """Enrichit la question avec des synonymes juridiques (question originale conservée).

    Retourne une seule chaîne : question + mots-clés pertinents sans doublons.
    """
    original = (user_question or "").strip()
    if not original:
        return original

    theme = detect_exchange_theme(original)
    keywords = _keywords_for_theme(theme)

    parts: List[str] = [original]
    seen: set = set()
    for token in re.findall(r"[a-zàâäéèêëîïôöùûüç0-9\-']+", _normalize_token(original)):
        if len(token) >= 3:
            seen.add(token)

    for kw in keywords:
        norm = _normalize_token(kw)
        if not norm or norm in seen:
            continue
        if any(norm in _normalize_token(existing) for existing in parts[1:]):
            continue
        parts.append(kw)
        for token in re.findall(r"[a-zàâäéèêëîïôöùûüç0-9\-']+", norm):
            if len(token) >= 3:
                seen.add(token)

    return " ".join(parts)


__all__ = [
    "build_exchange_query",
    "detect_exchange_theme",
    "is_import_equipment_question",
    "matches_exchange_profile",
    "_PROFILE_IDS",
]
