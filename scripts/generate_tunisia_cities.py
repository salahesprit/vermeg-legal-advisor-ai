#!/usr/bin/env python3
"""Génère knowledge/cities/tunisia_cities.json — ~350 municipalités tunisiennes.

Sources:
  - Wikipedia « List of cities in Tunisia » (INS RGPH 2024, ~350 communes)
  - open-admin-data (coordonnées délégations)
  - tunisia_cities.json existant (fiches enrichies conservées)
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge.city_loader import DEFAULT_CITIES_PATH, load_all_cities, save_cities
from knowledge.geographic_reasoner import load_governorate_features

USER_AGENT = "TunisiaInvestmentKnowledgeBot/1.0 (education; contact: local)"

WIKIPEDIA_MUNICIPALITIES_URL = (
    "https://en.wikipedia.org/w/api.php?"
    + urllib.parse.urlencode(
        {
            "action": "parse",
            "page": "List_of_cities_in_Tunisia",
            "prop": "text",
            "format": "json",
        }
    )
)

GOV_ALIASES: Dict[str, str] = {
    "beja": "Beja",
    "béja": "Beja",
    "ben arous": "Ben Arous",
    "gabes": "Gabès",
    "gabès": "Gabès",
    "kef": "Kef",
    "le kef": "Kef",
    "el kef": "Kef",
    "kebili": "Kebili",
    "kébili": "Kebili",
    "medenine": "Medenine",
    "médenine": "Medenine",
    "sidi bouzid": "Sidi Bouzid",
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower().strip())


def _slug(text: str) -> str:
    base = _normalize(text)
    base = re.sub(r"[^a-z0-9]+", "_", base)
    base = re.sub(r"_+", "_", base).strip("_")
    return base or "ville"


def _fetch(url: str, timeout: int = 45) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _fetch_json(url: str) -> Any:
    return json.loads(_fetch(url))


def _clean_name(name: str) -> str:
    name = re.sub(r"\[\[([^|\]]+\|)?([^\]]+)\]\]", r"\2", name)
    name = re.sub(r"<[^>]+>", "", name)
    name = name.replace("'''", "").replace("''", "").strip()
    name = re.sub(r"\s+", " ", name)
    return name


def _parse_population(raw: str) -> Optional[int]:
    raw = raw.replace(",", "").replace(" ", "").replace("\xa0", "").strip()
    if not raw or raw.upper() == "N/A":
        return None
    raw = raw.rstrip("+")
    m = re.search(r"(\d+)", raw)
    return int(m.group(1)) if m else None


def _cell_text(html_cell: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html_cell)
    text = re.sub(r"\s+", " ", text).strip()
    return _clean_name(text)


def parse_wikipedia_municipalities_html(html: str) -> List[Dict[str, Any]]:
    """Parse le tableau Wikipedia « List of municipalities by governorate »."""
    marker = "List of municipalities by governorate"
    start = html.find(marker)
    if start < 0:
        return []
    chunk = html[start:]
    table_start = chunk.find("<table")
    table_end = chunk.find("</table>", table_start)
    if table_start < 0 or table_end < 0:
        return []

    table_html = chunk[table_start:table_end]
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, flags=re.I | re.S)
    municipalities: List[Dict[str, Any]] = []
    current_gov = ""

    skip_name_patterns = (
        "aggregate",
        "sub-municipal",
        "other delegation",
        "final aggregate",
        "additional post-reform",
    )

    for row in rows[1:]:
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.I | re.S)
        if not cells:
            continue

        texts = [_cell_text(c) for c in cells]
        if texts[0].lower() in ("governorate", "code", "municipality"):
            continue

        ins_code = ""
        name = ""
        pop_raw = ""

        if len(texts) >= 4:
            current_gov = _canonical_governorate(texts[0])
            ins_code, name, pop_raw = texts[1], texts[2], texts[3]
        elif len(texts) == 3:
            if re.fullmatch(r"\d{4}", texts[0]):
                ins_code, name, pop_raw = texts[0], texts[1], texts[2]
            elif not texts[0]:
                name, pop_raw = texts[1], texts[2]
            else:
                continue
        else:
            continue

        if not current_gov:
            continue

        name = re.sub(r"\([^)]*\)", "", name).strip()
        if not name:
            continue
        low_name = name.lower()
        if any(p in low_name for p in skip_name_patterns):
            continue
        if pop_raw.lower() in ("aggregated in source", "n/a"):
            continue

        municipalities.append(
            {
                "name": name,
                "governorate": current_gov,
                "ins_code": ins_code,
                "population": _parse_population(pop_raw),
            }
        )

    return municipalities


def fetch_all_municipalities_from_wikipedia() -> List[Dict[str, Any]]:
    print("  Wikipedia (INS RGPH 2024)...")
    data = _fetch_json(WIKIPEDIA_MUNICIPALITIES_URL)
    html = data["parse"]["text"]["*"]
    parsed = parse_wikipedia_municipalities_html(html)
    print(f"  → {len(parsed)} municipalités extraites")
    return parsed


def fetch_delegations_fallback() -> List[Dict[str, Any]]:
    """Repli open-admin-data (264 délégations)."""
    url = (
        "https://raw.githubusercontent.com/open-admin-data/"
        "tunisia-administrative-divisions/master/data/all-delegation.json"
    )
    data = _fetch_json(url)
    out: List[Dict[str, Any]] = []
    for item in data:
        gov = item.get("parent", {}).get("name", {}).get("en", "")
        name = item.get("name", {}).get("en", "")
        geo = item.get("geo") or {}
        out.append(
            {
                "name": name,
                "governorate": gov,
                "ins_code": str(item.get("code", {}).get("id") or ""),
                "latitude": float(geo["lat"]) if geo.get("lat") else None,
                "longitude": float(geo["lon"]) if geo.get("lon") else None,
                "delegation": name,
            }
        )
    return out


def _canonical_governorate(name: str) -> str:
    key = _normalize(name)
    if key in GOV_ALIASES:
        return GOV_ALIASES[key]
    from knowledge.governorate_seed_data import TUNISIAN_GOVERNORATES

    for gov in TUNISIAN_GOVERNORATES:
        if _normalize(gov) == key:
            return gov
    return name.strip()


def _gov_features(governorate: str) -> Dict[str, Any]:
    return dict(load_governorate_features(governorate) or {})


def _default_record(
    name: str,
    governorate: str,
    *,
    ins_code: str = "",
    population: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    delegation: str = "",
) -> Dict[str, Any]:
    city_id = _slug(name)
    if ins_code:
        city_id = f"m{ins_code}"
    gov = _canonical_governorate(governorate)
    attrs = _gov_features(gov)

    record: Dict[str, Any] = {
        "id": city_id,
        "name": name,
        "governorate": gov,
        "aliases": sorted({ _normalize(name), _slug(name).replace("_", " ") }),
        "features": {},
    }
    if ins_code:
        record["ins_code"] = ins_code
    if delegation:
        record["delegation"] = delegation
    if population:
        record["population"] = population
    if latitude is not None:
        record["latitude"] = round(latitude, 6)
    if longitude is not None:
        record["longitude"] = round(longitude, 6)

    record["climate"] = {
        "sunshine_hours": attrs.get("annual_sunshine_hours"),
        "rainfall_mm": attrs.get("annual_rainfall_mm"),
    }
    record["investment"] = {
        "regional_development": bool(attrs.get("development_region")),
        "industrial_zone": bool(attrs.get("industrial_zone") or (attrs.get("industrial_zones") or 0) > 15),
        "tourist_zone": bool(attrs.get("coastal") or attrs.get("oasis") or attrs.get("desert")),
    }
    record["transport"] = {
        "airport": bool(attrs.get("international_airport") or attrs.get("airport")),
        "international_airport": bool(attrs.get("international_airport")),
        "port": bool(attrs.get("port_access") or attrs.get("coastal")),
        "highway": bool(attrs.get("highway")),
        "railway": bool(attrs.get("railway")),
    }
    record["features"] = {
        k: v
        for k, v in {
            "coastal": attrs.get("coastal"),
            "desert": attrs.get("desert"),
            "oasis": attrs.get("oasis"),
            "forest": attrs.get("forest"),
            "mountain": attrs.get("mountain") or attrs.get("mountainous"),
        }.items()
        if v
    }

    # Score tourisme minimal dérivé du gouvernorat
    tourism_score = 5.0
    if attrs.get("coastal"):
        tourism_score += 2.0
    if attrs.get("international_airport"):
        tourism_score += 1.0
    if attrs.get("oasis") or attrs.get("desert"):
        tourism_score += 0.5
    record["tourism"] = {
        "score": min(10.0, round(tourism_score, 1)),
        "beach": bool(attrs.get("coastal")),
    }
    record["economy"] = {"security": "bonne"}
    return record


def _merge_curated(base: Dict[str, Any], curated: Dict[str, Any]) -> Dict[str, Any]:
    """Conserve les fiches enrichies manuellement (sans écraser les métadonnées INS)."""
    preserve = frozenset(
        {"id", "name", "governorate", "ins_code", "population", "delegation", "latitude", "longitude"}
    )
    out = dict(base)
    for key, value in curated.items():
        if key in preserve:
            continue
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            merged = dict(out[key])
            merged.update(value)
            out[key] = merged
        elif value is not None:
            out[key] = value
    aliases = set(out.get("aliases") or [])
    aliases.update(curated.get("aliases") or [])
    aliases.add(_normalize(out.get("name", "")))
    out["aliases"] = sorted(a for a in aliases if a)
    return out


def _match_curated(
    name: str,
    governorate: str,
    curated_by_name: Dict[Tuple[str, str], Dict[str, Any]],
    curated_by_id: Dict[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    key = (_normalize(name), _normalize(governorate))
    if key in curated_by_name:
        return curated_by_name[key]
    slug = _slug(name)
    for cid, rec in curated_by_id.items():
        if _normalize(rec.get("name", "")) == _normalize(name):
            return rec
        if cid == slug:
            return rec
        if slug in (rec.get("aliases") or []):
            return rec
    return None


def build_cities_database() -> Dict[str, Dict[str, Any]]:
    existing = load_all_cities(DEFAULT_CITIES_PATH)
    curated_by_id = dict(existing)
    curated_by_name = {
        (_normalize(v.get("name", "")), _normalize(v.get("governorate", ""))): v
        for v in existing.values()
    }

    print("Téléchargement des municipalités...")
    municipalities = fetch_all_municipalities_from_wikipedia()

    if len(municipalities) < 200:
        print("Repli sur open-admin-data (264 délégations)...")
        municipalities = fetch_delegations_fallback()

    # Index coords délégations
    delegation_coords: Dict[Tuple[str, str], Tuple[float, float]] = {}
    for d in fetch_delegations_fallback():
        lat, lon = d.get("latitude"), d.get("longitude")
        if lat is not None and lon is not None:
            delegation_coords[(_normalize(d["name"]), _normalize(d["governorate"]))] = (lat, lon)

    cities: Dict[str, Dict[str, Any]] = {}
    seen_ids: set = set()

    for muni in municipalities:
        name = muni["name"]
        gov = _canonical_governorate(muni["governorate"])
        ins_code = str(muni.get("ins_code") or "").strip()
        city_id = f"m{ins_code}" if ins_code else _slug(name)
        if city_id in seen_ids:
            city_id = f"{city_id}_{_slug(gov)}"
        seen_ids.add(city_id)

        lat = muni.get("latitude")
        lon = muni.get("longitude")
        if lat is None or lon is None:
            coords = delegation_coords.get((_normalize(name), _normalize(gov)))
            if coords:
                lat, lon = coords

        base = _default_record(
            name,
            gov,
            ins_code=ins_code,
            population=muni.get("population"),
            latitude=lat,
            longitude=lon,
            delegation=muni.get("delegation") or name,
        )
        base["id"] = city_id

        curated = _match_curated(name, gov, curated_by_name, curated_by_id)
        if not curated and _normalize(name) in ("houmt el souk", "midoun", "ajim"):
            curated = curated_by_id.get("djerba") or curated_by_id.get("m5215")
        if curated:
            base = _merge_curated(base, curated)
            base["id"] = city_id

        cities[city_id] = base

    # Alias spéciaux connus
    alias_patches = {
        "m5215": ["djerba", "houmt souk", "houmt el souk", "ile de djerba", "jerba"],
        "m5216": ["midoun", "djerba midoun"],
        "m5217": ["ajim", "djerba ajim"],
        "m1534": ["hammamet", "hamamet"],
        "m3111": ["sousse", "sousse ville"],
        "m3411": ["sfax", "sfax ville"],
        "m6211": ["tozeur"],
        "m6214": ["nefta", "nafta"],
    }
    for cid, extra_aliases in alias_patches.items():
        if cid in cities:
            aliases = set(cities[cid].get("aliases") or [])
            aliases.update(extra_aliases)
            cities[cid]["aliases"] = sorted(aliases)

    return cities


def main() -> int:
    cities = build_cities_database()
    meta = {
        "version": 2,
        "description": "Base de connaissances territoriales — municipalités tunisiennes (investissement)",
        "updated_at": "2026-07-23",
        "municipality_count": len(cities),
        "sources": [
            "wikipedia_ins_rgph2024",
            "open_admin_data_delegations",
            "governorate_seed_data",
            "seed_curated",
        ],
    }
    save_cities(cities, cities_path=DEFAULT_CITIES_PATH, meta=meta)
    print(f"\n✓ {len(cities)} municipalités écrites → {DEFAULT_CITIES_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
