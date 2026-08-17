"""Résolution du niveau géographique : ville (tunisia_cities.json) vs gouvernorat (geographic_features.csv)."""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, Literal, Optional

GeoKnowledgeLevel = Literal["city", "governorate"]

_GOVERNORATE_LEVEL_RE = re.compile(
    r"\b(?:"
    r"gouvernorat|gouvernet|gouvernorats|"
    r"r[ée]gion|r[ée]gionale|"
    r"niveau\s+r[ée]gional"
    r")\b",
    re.IGNORECASE,
)

_CITY_LEVEL_RE = re.compile(
    r"\b(?:"
    r"ville|villes|commune|communes|municipalit[ée]|"
    r"localit[ée]"
    r")\b",
    re.IGNORECASE,
)

# Destinations / villes dont le nom ne coïncide pas avec le gouvernorat
_CITY_ONLY_ALIASES = frozenset(
    {
        "djerba",
        "jerba",
        "ile de djerba",
        "houmt souk",
        "houmt el souk",
        "hammamet",
        "hamamet",
        "la marsa",
        "marsa",
        "yasmine hammamet",
        "el kantaoui",
        "kantaoui",
        "port el kantaoui",
        "midoun",
        "ajim",
        "tabarka",
        "nefta",
        "nafta",
        "douz",
        "zarzis",
        "kelibia",
    }
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower().strip())


def asks_governorate_level(question: str) -> bool:
    """True si la question cible explicitement un gouvernorat / une région."""
    return bool(_GOVERNORATE_LEVEL_RE.search(question or ""))


def asks_city_level_explicit(question: str) -> bool:
    """True si la question mentionne explicitement ville / commune."""
    from investment_engine.city_recommendation import asks_best_city

    q = question or ""
    if asks_best_city(q):
        return True
    return bool(_CITY_LEVEL_RE.search(q))


def _question_mentions_city_only_alias(question: str) -> bool:
    q = _normalize(question)
    for alias in _CITY_ONLY_ALIASES:
        if re.search(rf"\b{re.escape(alias)}\b", q):
            return True
    return False


def _is_capital_same_as_governorate(city_record: Dict) -> bool:
    """True si la commune a le même nom que son gouvernorat (ex. Tozeur, Sousse)."""
    name = _normalize(str(city_record.get("name") or ""))
    gov = _normalize(str(city_record.get("governorate") or ""))
    return bool(name and gov and name == gov)


def resolve_geo_knowledge_level(
    question: str,
    *,
    city_record: Optional[Dict] = None,
    governorate: Optional[str] = None,
) -> GeoKnowledgeLevel:
    """Choisit la base géographique pour le pipeline investissement.

    - **governorate** → ``geographic_features.csv`` (24 gouvernorats)
    - **city** → ``knowledge/cities/tunisia_cities.json`` (municipalités)
    """
    q = question or ""

    if asks_city_level_explicit(q) and not asks_governorate_level(q):
        return "city"

    if asks_governorate_level(q):
        return "governorate"

    if city_record:
        if _question_mentions_city_only_alias(q):
            return "city"
        if not _is_capital_same_as_governorate(city_record):
            return "city"
        # Commune homonyme du gouvernorat (Tozeur, Sousse…) → analyse régionale par défaut
        return "governorate"

    if governorate:
        return "governorate"

    return "governorate"


def geo_knowledge_source_label(level: GeoKnowledgeLevel) -> str:
    if level == "city":
        return "knowledge/cities/tunisia_cities.json"
    return "knowledge/geographic_features.csv"
