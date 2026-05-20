"""Pre-built static package MCP tool."""
from __future__ import annotations
import logging
from typing import Optional
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from clients import get_client, resolve_city
from mcp_server.currency import to_inr, format_inr
from mcp_server.dates import nights_between, validate_future_date

log = logging.getLogger(__name__)


def _normalize_package(p: dict, nights: int) -> dict:
    price = (
        p.get("TotalPrice")
        or p.get("StartingPrice")
        or p.get("Price")
        or 0
    )
    currency = p.get("Currency") or "AED"
    price_inr = to_inr(price, currency)

    images = p.get("Images") or p.get("PackageImages") or []
    image_url = None
    if images:
        first = images[0]
        image_url = first if isinstance(first, str) else first.get("ImageUrl") or first.get("Url")

    return {
        "package_id": p.get("PackageID") or p.get("PackageId"),
        "name": p.get("PackageName") or p.get("Name"),
        "nights": p.get("NoofNights") or nights,
        "price_total_inr": round(price_inr, 2),
        "price_per_night_inr": round(price_inr / nights, 2) if nights > 0 else round(price_inr, 2),
        "price_display": format_inr(price_inr),
        "currency_original": currency,
        "image_url": image_url,
        "highlights": p.get("Highlights") or [],
        "inclusions": (p.get("Inclusions") or "")[:300] if isinstance(p.get("Inclusions"), str) else [],
        "description_short": (p.get("ShortDescription") or "")[:200],
    }


def list_packages(
    destination_city: str,
    check_in: str,
    check_out: str,
    adults: int = 2,
    children: int = 0,
    child_ages: Optional[list[int]] = None,
    nationality: str = "Indian",
    residency: str = "India",
    max_results: int = 10,
) -> dict:
    """List static pre-built packages for a destination."""
    for field, val in [("check_in", check_in), ("check_out", check_out)]:
        err = validate_future_date(val, field)
        if err:
            return {"error": True, "message": err}

    city = resolve_city(destination_city)
    if not city:
        return {"error": True, "message": f"Unknown city: {destination_city}"}

    nights = nights_between(check_in, check_out)
    child_ages = child_ages or [0, 0]
    # API expects child1Age + child2Age explicitly
    c1 = child_ages[0] if len(child_ages) > 0 else 0
    c2 = child_ages[1] if len(child_ages) > 1 else 0

    payload = {
        "cityID": city.get("city_id") or 0,
        "nationality": nationality,
        "residency": residency,
        "checkInDate": check_in,
        "checkOutDate": check_out,
        "noofNights": nights,
        "rooms": [{
            "roomNo": 1,
            "roomName": "Standard",
            "roomType": "Standard",
            "noofAdults": adults,
            "noofChild": children,
            "child1Age": c1,
            "child2Age": c2,
        }],
        "countryId": str(city.get("country_id", "213")),
        "packageId": 0,
        "livingName": "",
        "regionId": 0,
        "AgentMarkup": 0,
    }

    client = get_client()
    resp = client.list_packages(payload)
    if resp.get("error"):
        return {"error": True, "message": resp.get("message"), "details": resp}

    packages = (
        resp.get("Packages")
        or resp.get("packages")
        or resp.get("Data", {}).get("Packages", [])
        or resp.get("data", [])
        or []
    )
    if not isinstance(packages, list):
        packages = []

    options = [_normalize_package(p, nights) for p in packages]
    options = [o for o in options if o["price_total_inr"] > 0]
    options.sort(key=lambda x: x["price_total_inr"])
    options = options[:max_results]

    return {
        "search_params": {
            "destination": destination_city,
            "check_in": check_in,
            "check_out": check_out,
            "nights": nights,
            "adults": adults,
            "children": children,
        },
        "total_results": len(packages),
        "options": options,
    }
