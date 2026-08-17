"""Chargement des profils de projets depuis profiles.json."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional


PROFILES_PATH = Path(__file__).resolve().with_name("profiles.json")


@lru_cache(maxsize=1)
def load_profiles() -> Dict[str, Dict[str, Any]]:
    """Charge tous les profils de projet (cache en mémoire)."""
    if not PROFILES_PATH.exists():
        raise FileNotFoundError(f"Fichier de profils introuvable : {PROFILES_PATH}")
    return json.loads(PROFILES_PATH.read_text(encoding="utf-8"))


def get_profile(project_type: str) -> Optional[Dict[str, Any]]:
    """Retourne un profil par identifiant."""
    return load_profiles().get(project_type)


def list_profile_types() -> List[str]:
    return list(load_profiles().keys())
