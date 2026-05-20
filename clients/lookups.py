"""Lookup helpers — resolve city names to API IDs/IATA codes."""
import json
from pathlib import Path
from typing import Optional

_DATA_PATH = Path(__file__).parent.parent / "data" / "cities.json"


def _load():
    """Load lookup data fresh from disk. Called at import."""
    with open(_DATA_PATH) as f:
        return json.load(f)


_LOOKUPS = _load()

CITIES = _LOOKUPS["cities"]
COUNTRY_ALIASES = _LOOKUPS["country_aliases"]
DUBAI_AIRPORT = _LOOKUPS["default_dubai_airport"]
HOTEL_NAMES = _LOOKUPS.get("hotel_names", {})


def reload_lookups():
    """Force-reload from disk (useful after editing cities.json without restart)."""
    global _LOOKUPS, CITIES, COUNTRY_ALIASES, DUBAI_AIRPORT, HOTEL_NAMES
    _LOOKUPS = _load()
    CITIES = _LOOKUPS["cities"]
    COUNTRY_ALIASES = _LOOKUPS["country_aliases"]
    DUBAI_AIRPORT = _LOOKUPS["default_dubai_airport"]
    HOTEL_NAMES = _LOOKUPS.get("hotel_names", {})


def resolve_city(name: str) -> Optional[dict]:
    """Resolve a city name (case-insensitive) to its full record."""
    if not name:
        return None
    key = name.strip().lower()
    for suffix in [", india", ", uae", " city"]:
        if key.endswith(suffix):
            key = key[: -len(suffix)]
    return CITIES.get(key)


def resolve_iata(name: str) -> Optional[str]:
    """Get IATA code for a city."""
    rec = resolve_city(name)
    return rec["iata"] if rec else None


def resolve_country_id(name: str) -> Optional[int]:
    """Get country ID by name."""
    if not name:
        return None
    return COUNTRY_ALIASES.get(name.strip().lower())


def lookup_hotel_name(hotel_id) -> Optional[str]:
    """Get a display name for a hotel ID (from curated lookup)."""
    if hotel_id is None:
        return None
    return HOTEL_NAMES.get(str(hotel_id))


def list_indian_origins() -> list[dict]:
    """Return all Indian cities (for UI dropdown)."""
    return [c for c in CITIES.values() if c["country_name"] == "India"]


def list_destinations() -> list[dict]:
    """Return all non-Indian cities (currently just Dubai)."""
    return [c for c in CITIES.values() if c["country_name"] != "India"]