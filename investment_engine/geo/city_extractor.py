"""Extraction de la ville depuis une question en langage naturel."""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

from knowledge.city_loader import build_alias_index, resolve_city


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower().strip()


_LOC_STOPWORDS = frozenset(
    {
        "est",
        "ce",
        "cest",
        "que",
        "qui",
        "un",
        "une",
        "le",
        "la",
        "les",
        "des",
        "du",
        "de",
        "pour",
        "avec",
        "sans",
        "sur",
        "dans",
        "bon",
        "bonne",
        "meilleur",
        "meilleure",
        "investissement",
        "projet",
        "gouvernorat",
        "gouvernat",
        "region",
        "ville",
        "commune",
    }
)


def _candidate_place_name(raw: str) -> str:
    """Garde les premiers mots du lieu, avant la suite de la phrase."""
    tokens: List[str] = []
    for token in re.split(r"[\s,;:!?]+", (raw or "").strip()):
        if not token:
            continue
        if token in _LOC_STOPWORDS:
            break
        tokens.append(token)
        if len(tokens) >= 4:
            break
    return " ".join(tokens).strip(" .,;:!?-'")


def extract_city(question: str) -> Optional[str]:
    """Retourne le nom canonique de la ville si reconnue dans la base."""
    record = extract_city_record(question)
    if record:
        return str(record.get("name") or record.get("id"))
    return None


def extract_city_record(question: str) -> Optional[Dict]:
    """Retourne l'enregistrement ville complet."""
    if not question or not question.strip():
        return None

    normalized_question = _normalize(question)
    alias_index = build_alias_index()

    found: List[Tuple[int, str, str]] = []
    for alias, city_id in alias_index.items():
        if len(alias) < 3:
            continue
        match = re.search(rf"\b{re.escape(alias)}\b", normalized_question)
        if match:
            found.append((match.start(), alias, city_id))

    if not found:
        for pattern in (
            r"\b(?:a|à|au|en|dans|ville de|commune de|sur)\s+([a-zà-ÿ\s\-']{3,40})",
        ):
            for match in re.finditer(pattern, normalized_question, re.I):
                candidate = _candidate_place_name(match.group(1))
                if not candidate:
                    continue
                record = resolve_city(candidate)
                if record:
                    return record

        for token in re.findall(r"[a-zà-ÿ]{4,}", normalized_question):
            if token in _LOC_STOPWORDS:
                continue
            record = resolve_city(token)
            if record:
                return record
        return None

    found.sort(key=lambda x: (-len(x[1]), x[0]))
    city_id = found[0][2]
    return resolve_city(city_id)


def extract_cities(question: str) -> List[str]:
    """Toutes les villes citées (ordre d'apparition, sans doublon)."""
    if not question:
        return []
    normalized_question = _normalize(question)
    alias_index = build_alias_index()
    found: List[Tuple[int, str]] = []
    seen: set = set()

    for alias, city_id in sorted(alias_index.items(), key=lambda kv: len(kv[0]), reverse=True):
        if len(alias) < 3:
            continue
        for match in re.finditer(rf"\b{re.escape(alias)}\b", normalized_question):
            if city_id not in seen:
                seen.add(city_id)
                record = resolve_city(city_id)
                if record:
                    found.append((match.start(), str(record.get("name") or city_id)))

    found.sort(key=lambda x: x[0])
    return [name for _, name in found]
