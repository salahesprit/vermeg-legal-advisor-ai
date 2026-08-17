"""Chargement et résolution de la base de connaissances villes (Tunisie)."""

from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

KNOWLEDGE_DIR = Path(__file__).resolve().parent
DEFAULT_CITIES_PATH = KNOWLEDGE_DIR / "cities" / "tunisia_cities.json"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower().strip()


@lru_cache(maxsize=1)
def _load_raw(path: str) -> Dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {"cities": {}, "meta": {"version": 1}}
    with p.open(encoding="utf-8") as handle:
        return json.load(handle)


def load_all_cities(cities_path: Path = DEFAULT_CITIES_PATH) -> Dict[str, Dict[str, Any]]:
    """Retourne {city_id: record}."""
    data = _load_raw(str(cities_path.resolve()))
    cities = data.get("cities") or {}
    return {str(k): dict(v) for k, v in cities.items()}


def get_city(city_id: str, cities_path: Path = DEFAULT_CITIES_PATH) -> Optional[Dict[str, Any]]:
    cities = load_all_cities(cities_path)
    if city_id in cities:
        return cities[city_id]
    key = _normalize(city_id)
    for cid, record in cities.items():
        if _normalize(cid) == key or _normalize(record.get("name", "")) == key:
            return record
    return None


def _article_stripped_alias(alias: str) -> Optional[str]:
    """« la marsa » → « marsa » (usage courant sans article)."""
    for article in ("la ", "le ", "les ", "el ", "ett ", "dar "):
        if alias.startswith(article) and len(alias) > len(article) + 2:
            short = alias[len(article) :].strip()
            if len(short) >= 3:
                return short
    return None


def build_alias_index(cities_path: Path = DEFAULT_CITIES_PATH) -> Dict[str, str]:
    """alias normalisé -> city_id (priorité au nom canonique de la commune)."""
    index: Dict[str, str] = {}
    cities = load_all_cities(cities_path)
    for city_id, record in cities.items():
        canonical = _normalize(str(record.get("name") or ""))
        names = [record.get("name", ""), city_id] + list(record.get("aliases") or [])
        for name in names:
            alias = _normalize(str(name))
            if not alias:
                continue
            existing_id = index.get(alias)
            if existing_id is None:
                index[alias] = city_id
            elif alias == canonical:
                index[alias] = city_id
            short = _article_stripped_alias(alias)
            if short and short not in index:
                index[short] = city_id
    return index


def resolve_city(name_or_id: str, cities_path: Path = DEFAULT_CITIES_PATH) -> Optional[Dict[str, Any]]:
    if not name_or_id:
        return None
    cities = load_all_cities(cities_path)
    key = _normalize(name_or_id)
    if key in cities:
        return cities[key]
    alias_index = build_alias_index(cities_path)
    city_id = alias_index.get(key)
    if city_id:
        return cities.get(city_id)
    return None


def city_governorate(city_record: Dict[str, Any]) -> str:
    return str(city_record.get("governorate") or "")


def city_display_name(city_record: Dict[str, Any]) -> str:
    return str(city_record.get("name") or city_record.get("id") or "")


def merged_city_features(city_record: Dict[str, Any]) -> Dict[str, Any]:
    """Fusionne features plates + sections thématiques pour le scoring."""
    out: Dict[str, Any] = dict(city_record.get("features") or {})
    tourism = city_record.get("tourism") or {}
    transport = city_record.get("transport") or {}
    climate = city_record.get("climate") or {}
    investment = city_record.get("investment") or {}

    if tourism.get("beach") or tourism.get("types"):
        out.setdefault("coastal", True)
    if tourism.get("score", 0) >= 8:
        out.setdefault("tourism_hub", True)
    if transport.get("international_airport"):
        out["international_airport"] = True
    if transport.get("airport"):
        out.setdefault("airport", True)
    if transport.get("port"):
        out.setdefault("port_access", True)
    if transport.get("highway"):
        out["highway"] = True
    if transport.get("railway"):
        out["railway"] = True
    if investment.get("tourist_zone"):
        out["tourist_zone"] = True
    if investment.get("regional_development"):
        out["development_region"] = True
    if investment.get("industrial_zone"):
        out["industrial_zone"] = True
    if climate.get("sunshine_hours"):
        out["annual_sunshine_hours"] = climate["sunshine_hours"]
    if climate.get("rainfall_mm") is not None:
        out["annual_rainfall_mm"] = climate["rainfall_mm"]
    if climate.get("average_temp_c") is not None:
        out["average_temp_c"] = climate["average_temp_c"]
    return out


def list_cities_by_governorate(
    governorate: str,
    cities_path: Path = DEFAULT_CITIES_PATH,
) -> List[Dict[str, Any]]:
    gov_key = _normalize(governorate)
    return [
        rec
        for rec in load_all_cities(cities_path).values()
        if _normalize(str(rec.get("governorate") or "")) == gov_key
    ]


def save_cities(
    cities: Dict[str, Dict[str, Any]],
    *,
    cities_path: Path = DEFAULT_CITIES_PATH,
    meta: Optional[Dict[str, Any]] = None,
) -> None:
    cities_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "meta": meta or {"version": 1, "description": "Base de connaissances territoriales — villes tunisiennes"},
        "cities": cities,
    }
    with cities_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    _load_raw.cache_clear()
