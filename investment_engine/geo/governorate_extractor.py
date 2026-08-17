"""Extraction du gouvernorat depuis une question en langage naturel."""

from __future__ import annotations

import re
import unicodedata
from difflib import get_close_matches
from typing import Dict, List, Optional, Tuple


# Alias normalisés -> nom canonique (aligné sur geographic_knowledge_base.csv)
GOVERNORATE_ALIASES: Dict[str, str] = {
    "ariana": "Ariana",
    "beja": "Beja",
    "béja": "Beja",
    "ben arous": "Ben Arous",
    "bizerte": "Bizerte",
    "gabes": "Gabès",
    "gabès": "Gabès",
    "gafsa": "Gafsa",
    "jendouba": "Jendouba",
    "jadouba": "Jendouba",
    "gendouba": "Jendouba",
    "jendoubah": "Jendouba",
    "kairouan": "Kairouan",
    "kasserine": "Kasserine",
    "kassérine": "Kasserine",
    "kebili": "Kebili",
    "kébili": "Kebili",
    "kef": "Kef",
    "le kef": "Kef",
    "mahdia": "Mahdia",
    "manouba": "Manouba",
    "manubah": "Manouba",
    "medenine": "Medenine",
    "médenine": "Medenine",
    "monastir": "Monastir",
    "nabeul": "Nabeul",
    "sfax": "Sfax",
    "sidi bouzid": "Sidi Bouzid",
    "sidi bou zid": "Sidi Bouzid",
    "siliana": "Siliana",
    "sousse": "Sousse",
    "tataouine": "Tataouine",
    "tatouine": "Tataouine",
    "tozeur": "Tozeur",
    "tunis": "Tunis",
    "zaghouan": "Zaghouan",
}

# Noms canoniques triés par longueur décroissante (match le plus spécifique d'abord)
CANONICAL_GOVERNORATES: Tuple[str, ...] = tuple(
    sorted(set(GOVERNORATE_ALIASES.values()), key=len, reverse=True)
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower().strip()


def _build_lookup() -> Dict[str, str]:
    lookup: Dict[str, str] = {}
    for alias, canonical in GOVERNORATE_ALIASES.items():
        lookup[_normalize(alias)] = canonical
    for canonical in CANONICAL_GOVERNORATES:
        lookup[_normalize(canonical)] = canonical
    return lookup


_LOOKUP = _build_lookup()
_ALIAS_KEYS = list(_LOOKUP.keys())


def _fuzzy_match(candidate: str, cutoff: float = 0.82) -> Optional[str]:
    """Rapprochement flou pour tolérer les fautes de frappe (ex. jadouba -> jendouba)."""
    normalized = _normalize(candidate)
    if normalized in _LOOKUP:
        return _LOOKUP[normalized]
    matches = get_close_matches(normalized, _ALIAS_KEYS, n=1, cutoff=cutoff)
    if matches:
        return _LOOKUP[matches[0]]
    return None


def _resolve_candidate(candidate: str) -> Optional[str]:
    canonical = _LOOKUP.get(_normalize(candidate))
    if canonical:
        return canonical
    for alias, name in sorted(_LOOKUP.items(), key=lambda kv: len(kv[0]), reverse=True):
        if alias in candidate or candidate.endswith(alias):
            return name
    return _fuzzy_match(candidate)


def extract_governorate(question: str) -> Optional[str]:
    """Extrait le gouvernorat cité dans la question.

    Stratégie :
    1. Patterns « à / dans / sur + gouvernorat »
    2. Recherche directe du nom de gouvernorat dans le texte
    """
    if not question or not question.strip():
        return None

    normalized_question = _normalize(question)

    # Pattern explicite : « à Tataouine », « dans le gouvernorat de Gabès »
    location_patterns = [
        r"\b(?:a|à|au|en|dans|sur|gouvernorat de|wilaya de|region de|région de)\s+([a-zàâäéèêëïîôùûü\s\-']{3,40})",
    ]
    for pattern in location_patterns:
        for match in re.finditer(pattern, normalized_question, re.IGNORECASE):
            candidate = match.group(1).strip(" .,;:!?")
            canonical = _resolve_candidate(candidate)
            if canonical:
                return canonical

    # Recherche directe par alias (plus long d'abord)
    for alias, canonical in sorted(_LOOKUP.items(), key=lambda kv: len(kv[0]), reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", normalized_question):
            return canonical

    # Dernier recours : mots du texte rapprochés d'un gouvernorat
    for token in re.findall(r"[a-zàâäéèêëïîôùûü]{4,}", normalized_question):
        canonical = _fuzzy_match(token)
        if canonical:
            return canonical

    return None


def extract_governorates(question: str) -> List[str]:
    """Extrait tous les gouvernorats cités (ordre d'apparition, sans doublon)."""
    if not question or not question.strip():
        return []

    normalized_question = _normalize(question)
    found: List[tuple[int, str]] = []

    def _append(pos: int, canonical: str) -> None:
        found.append((pos, canonical))

    for alias, canonical in sorted(_LOOKUP.items(), key=lambda kv: len(kv[0]), reverse=True):
        for match in re.finditer(rf"\b{re.escape(alias)}\b", normalized_question):
            _append(match.start(), canonical)

    # « Tozeur ou Tataouine » — segments autour de « ou »
    for match in re.finditer(
        r"([a-zàâäéèêëïîôùûü\-']{3,40})\s+ou\s+([a-zàâäéèêëïîôùûü\-']{3,40})",
        normalized_question,
        re.I,
    ):
        for idx, group in enumerate((match.group(1), match.group(2)), start=1):
            token = group.strip(" .,;:!?")
            canonical = _resolve_candidate(token) or _fuzzy_match(token, cutoff=0.78)
            if canonical:
                _append(match.start() + idx, canonical)

    # Fuzzy sur tokens isolés (ex. « tatouine » → Tataouine)
    for match in re.finditer(r"[a-zàâäéèêëïîôùûü]{4,}", normalized_question):
        token = match.group(0)
        if token in {"meilleur", "meilleure", "projet", "panneau", "panneaux", "photovoltaique", "solaire"}:
            continue
        canonical = _fuzzy_match(token, cutoff=0.78)
        if canonical:
            _append(match.start(), canonical)

    found.sort(key=lambda x: x[0])
    seen: set = set()
    ordered: List[str] = []
    for _, canonical in found:
        key = canonical.casefold()
        if key not in seen:
            seen.add(key)
            ordered.append(canonical)
    return ordered
