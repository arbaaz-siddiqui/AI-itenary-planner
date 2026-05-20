"""Tour search MCP tool."""
from __future__ import annotations
import json as _json
import logging
from pathlib import Path
from typing import Optional
import sys

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from clients import get_client, resolve_city
from mcp_server.currency import to_inr, format_inr
from mcp_server.dates import validate_future_date

log = logging.getLogger(__name__)


def _strip_html(s: str) -> str:
    if not s:
        return ""
    import re
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _build_image_url(path: str):
    if not path:
        return None
    if path.startswith("http"):
        return path
    return "https://apiv2.activitylinker.com/uploads/" + path.lstrip("/")


def _dump_raw_to_disk(list_resp, rate_resp):
    try:
        samples_dir = Path(__file__).parent.parent.parent / "data" / "samples"
        samples_dir.mkdir(parents=True, exist_ok=True)
        def trunc(obj, depth=0):
            if depth > 6:
                return "...deep..."
            if isinstance(obj, list):
                return [trunc(x, depth + 1) for x in obj[:3]]
            if isinstance(obj, dict):
                return {k: trunc(v, depth + 1) for k, v in obj.items()}
            if isinstance(obj, str) and len(obj) > 300:
                return obj[:300] + "..."
            return obj
        payload = {
            "LIST_endpoint": {
                "top_keys": list(list_resp.keys()) if isinstance(list_resp, dict) else None,
                "truncated": trunc(list_resp),
            },
            "RATE_endpoint": {
                "top_keys": list(rate_resp.keys()) if isinstance(rate_resp, dict) else None,
                "truncated": trunc(rate_resp),
            },
        }
        with open(samples_dir / "TOURS_RAW.json", "w") as f:
            _json.dump(payload, f, indent=2, default=str)
    except Exception as e:
        log.warning("Could not dump raw tour response: %s", e)


def _normalize_tour(tour: dict, rate: Optional[dict]) -> dict:
    """Merge tour metadata + rate. Real shape uses tourID, tourName, etc."""
    price = 0.0
    currency = "AED"
    if rate:
        price = rate.get("finalRate") or rate.get("FinalRate") or 0
        currency = rate.get("currencyCode") or rate.get("CurrencyCode") or "AED"
    try:
        price = float(price)
    except (TypeError, ValueError):
        price = 0.0
    price_inr = to_inr(price, currency)

    # Image: real shape has imagePath at top level
    image_path = (
        tour.get("imagePath") or tour.get("ImagePath")
        or tour.get("tourImagePath") or tour.get("TourImagePath")
    )
    image_url = _build_image_url(image_path) if image_path else None

    # Confirmed real fields:
    return {
        "tour_id": tour.get("tourID") or tour.get("tourId") or tour.get("TourID") or tour.get("TourId"),
        "name": tour.get("tourName") or tour.get("TourName") or "Unknown Tour",
        "category": tour.get("tourTypeName") or tour.get("TourTypeName"),
        "duration": tour.get("duration") or tour.get("Duration"),
        "price_per_adult_inr": round(price_inr, 2),
        "price_display": format_inr(price_inr),
        "currency_original": currency,
        "image_url": image_url,
        "rating": tour.get("tourrating") or tour.get("tourRating"),
        "reviews_count": tour.get("reviewsCount"),
        "city": tour.get("cityName"),
        "country": tour.get("countryName"),
        "supplier": tour.get("supplierName"),
        "description_short": _strip_html(
            tour.get("tourShortDescription") or tour.get("description") or ""
        )[:200],
        "address": tour.get("address"),
        "is_recommended": tour.get("isRecommanded", False),
    }


def _extract_list(resp: dict, *keys) -> list:
    """Find a list at result.* or top-level under any of the candidate keys.

    Some endpoints return result as a list directly (not a dict).
    """
    if not isinstance(resp, dict):
        return []
    result = resp.get("result") or resp.get("Result")
    # If result itself is a list, return it
    if isinstance(result, list):
        return result
    # Otherwise look for keys inside result
    if isinstance(result, dict):
        for k in keys:
            v = result.get(k)
            if isinstance(v, list):
                return v
    # Top-level fallback
    for k in keys:
        v = resp.get(k)
        if isinstance(v, list):
            return v
    return []


def search_tours(
    destination_city: str,
    travel_date: Optional[str] = None,
    tour_category_id: int = 0,
    max_results: int = 10,
) -> dict:
    if travel_date:
        err = validate_future_date(travel_date, "travel_date")
        if err:
            return err

    city = resolve_city(destination_city)
    if not city:
        return {"error": True, "message": f"Unknown city: {destination_city}"}

    payload = {
        "countryId": city.get("country_id"),
        "cityID": city.get("city_id"),
        "tourCategoryId": tour_category_id,
        "transferTypeID": 0,
        "tourIDs": "",
        "travelDate": travel_date or "",
    }

    client = get_client()
    list_resp = client.search_tours(payload)
    rate_resp = client.get_tour_rates(payload)

    _dump_raw_to_disk(list_resp, rate_resp)

    # CONFIRMED REAL KEY: result.tourStaticlists
    tour_metas = _extract_list(
        list_resp,
        "tourStaticlists", "TourStaticlists",
        "list", "tours", "Tours", "tourList", "TourList",
    )

    # Rate endpoint returns result as a list directly
    rates = _extract_list(
        rate_resp,
        "rates", "tours", "Tours", "list",
    )

    rates_by_id = {}
    for r in rates:
        tid = r.get("tourID") or r.get("tourId") or r.get("TourID")
        if tid is not None:
            rates_by_id[tid] = r

    options = []
    for meta in tour_metas:
        tid = meta.get("tourID") or meta.get("tourId") or meta.get("TourID")
        rate = rates_by_id.get(tid)
        options.append(_normalize_tour(meta, rate))

    # Sort: priced first, by price asc
    options.sort(key=lambda x: (x["price_per_adult_inr"] == 0, x["price_per_adult_inr"] or 99999999))
    options = options[:max_results]

    return {
        "search_params": {
            "destination": destination_city,
            "travel_date": travel_date,
            "category_id": tour_category_id,
        },
        "total_results": len(tour_metas),
        "options": options,
        "cheapest_price_inr": next((o["price_per_adult_inr"] for o in options if o["price_per_adult_inr"] > 0), None),
    }


def get_tour_details(tour_id: int) -> dict:
    client = get_client()
    resp = client.get_tour_details(tour_id)
    if resp.get("error"):
        return {"error": True, "message": resp.get("message")}
    return {"tour_id": tour_id, "details": resp}