"""Chargement des profils métier de projet (knowledge/project_profiles.json)."""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

PROFILES_PATH = Path(__file__).resolve().parent / "project_profiles.json"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower().strip()


@lru_cache(maxsize=1)
def load_project_profiles(path: str = str(PROFILES_PATH)) -> Dict[str, Dict[str, Any]]:
    profile_path = Path(path)
    if not profile_path.exists():
        raise FileNotFoundError(f"Profils projet introuvables : {profile_path}")
    return json.loads(profile_path.read_text(encoding="utf-8"))


def detect_project_type(question: str) -> Optional[str]:
    """Identifie le type de projet via mots-clés du profil métier."""
    normalized = _normalize(question)
    profiles = load_project_profiles()

    best_type: Optional[str] = None
    best_score = 0

    for project_type, profile in profiles.items():
        score = 0
        for keyword in profile.get("keywords", []):
            kw = _normalize(keyword)
            if re.search(rf"\b{re.escape(kw)}\b", normalized):
                score += 2
            elif kw in normalized:
                score += 1
        if score > best_score:
            best_score = score
            best_type = project_type

    if best_score == 0 and re.search(r"\b(usine|industrie|industriel)\b", normalized):
        return "industry"

    if best_score == 0 and re.search(
        r"photov[oô]?t?aique|photovoltaique|photovaltaique|panneau(?:x)?\s+photo",
        normalized,
    ):
        return "photovoltaic"

    if best_score == 0 and re.search(r"\bpanneau", normalized) and re.search(
        r"solaire|photo|volt|energie|[ée]nergie", normalized,
    ):
        return "photovoltaic"

    return best_type


def get_project_profile(project_type: str) -> Optional[Dict[str, Any]]:
    profiles = load_project_profiles()
    return profiles.get(project_type)
