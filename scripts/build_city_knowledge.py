#!/usr/bin/env python3
"""Enrichissement offline de la base de connaissances villes (Tunisie).

Usage:
  py scripts/build_city_knowledge.py --list
  py scripts/build_city_knowledge.py --enrich
  py scripts/build_city_knowledge.py --enrich --city djerba
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge.city_loader import DEFAULT_CITIES_PATH, load_all_cities, save_cities

OPEN_METEO_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
WIKIPEDIA_API = "https://fr.wikipedia.org/w/api.php"


def _fetch_json(url: str, timeout: int = 25) -> Optional[Dict[str, Any]]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TunisiaInvestmentBot/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"  [warn] requête échouée : {exc}")
        return None


def enrich_climate_from_open_meteo(city: Dict[str, Any], year: int = 2023) -> Dict[str, Any]:
    """Met à jour climate.* depuis Open-Meteo (moyennes annuelles)."""
    lat = city.get("latitude")
    lon = city.get("longitude")
    if lat is None or lon is None:
        return city

    params = urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "start_date": f"{year}-01-01",
        "end_date": f"{year}-12-31",
        "daily": "temperature_2m_mean,precipitation_sum,sunshine_duration",
        "timezone": "Africa/Tunis",
    })
    data = _fetch_json(f"{OPEN_METEO_ARCHIVE}?{params}")
    if not data:
        return city

    daily = data.get("daily") or {}
    temps = [t for t in (daily.get("temperature_2m_mean") or []) if t is not None]
    rains = [r for r in (daily.get("precipitation_sum") or []) if r is not None]
    sun = [s for s in (daily.get("sunshine_duration") or []) if s is not None]

    climate = dict(city.get("climate") or {})
    if temps:
        climate["average_temp_c"] = round(sum(temps) / len(temps), 1)
    if rains:
        climate["rainfall_mm"] = round(sum(rains), 0)
    if sun:
        # sunshine_duration en secondes par jour -> heures/an
        climate["sunshine_hours"] = round(sum(sun) / 3600.0, 0)
        climate["climate_source"] = f"open_meteo_{year}"

    out = dict(city)
    out["climate"] = climate
    return out


def enrich_wikipedia_summary(city: Dict[str, Any]) -> Dict[str, Any]:
    """Ajoute un résumé Wikipedia FR si disponible."""
    name = city.get("name") or city.get("id")
    if not name:
        return city

    params = urllib.parse.urlencode({
        "action": "query",
        "format": "json",
        "prop": "extracts",
        "exintro": 1,
        "explaintext": 1,
        "titles": str(name),
    })
    data = _fetch_json(f"{WIKIPEDIA_API}?{params}")
    if not data:
        return city

    pages = (data.get("query") or {}).get("pages") or {}
    for page in pages.values():
        extract = (page.get("extract") or "").strip()
        if extract and "may refer to" not in extract.lower():
            out = dict(city)
            sources = list(out.get("sources") or [])
            if "wikipedia_fr" not in sources:
                sources.append("wikipedia_fr")
            out["sources"] = sources
            out["wikipedia_summary"] = extract[:800]
            return out
    return city


def enrich_city(city: Dict[str, Any], *, wikipedia: bool = True) -> Dict[str, Any]:
    updated = enrich_climate_from_open_meteo(city)
    if wikipedia:
        updated = enrich_wikipedia_summary(updated)
    updated["enriched_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return updated


def main() -> int:
    parser = argparse.ArgumentParser(description="Enrichir tunisia_cities.json")
    parser.add_argument("--list", action="store_true", help="Lister les villes indexées")
    parser.add_argument("--enrich", action="store_true", help="Enrichir via Open-Meteo (+ Wikipedia)")
    parser.add_argument("--city", help="ID ville (ex. djerba) — sinon toutes")
    parser.add_argument("--no-wikipedia", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_CITIES_PATH)
    args = parser.parse_args()

    cities = load_all_cities(args.output)

    if args.list:
        for cid, rec in sorted(cities.items(), key=lambda kv: kv[1].get("name", kv[0])):
            gov = rec.get("governorate", "?")
            print(f"  {cid:20} {rec.get('name', cid):25} ({gov})")
        return 0

    if not args.enrich:
        parser.print_help()
        return 1

    targets = {args.city: cities[args.city]} if args.city else cities
    if args.city and args.city not in cities:
        print(f"Ville inconnue : {args.city}")
        return 1

    updated_count = 0
    for city_id, record in targets.items():
        print(f"Enrichissement : {record.get('name', city_id)}...")
        cities[city_id] = enrich_city(
            record,
            wikipedia=not args.no_wikipedia,
        )
        updated_count += 1

    meta = {
        "version": 1,
        "description": "Base de connaissances territoriales — villes tunisiennes (investissement)",
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "sources": ["seed_curated", "open_meteo", "wikipedia_fr"],
    }
    save_cities(cities, cities_path=args.output, meta=meta)
    print(f"Terminé — {updated_count} ville(s) enrichie(s) → {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
