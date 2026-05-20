"""Restaurant search MCP tool."""
from __future__ import annotations
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from clients import get_client, resolve_city
from mcp_server.currency import to_inr, format_inr
from mcp_server.dates import to_mm_dd_yyyy, validate_future_date

log = logging.getLogger(__name__)

# ActivityLinker hosts images at this CDN-like prefix (observed in samples)
RESTAURANT_IMAGE_PREFIX = "https://apiv2.activitylinker.com/uploads/"


def _strip_html(s: str) -> str:
    """Crude HTML tag stripper for description text."""
    if not s:
        return ""
    import re
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _build_image_url(path: str) -> str | None:
    if not path:
        return None
    if path.startswith("http"):
        return path
    return RESTAURANT_IMAGE_PREFIX + path.lstrip("/")


def _normalize_restaurant(r: dict) -> dict:
    """Normalize one restaurant from the ActivityLinker `result.list[]` shape."""
    # Real shape: priceStarts: { perPersonPrice: float, currency: "AED " }
    price_obj = r.get("priceStarts") or r.get("PriceStarts") or {}
    price = price_obj.get("perPersonPrice") or price_obj.get("PerPersonPrice") or 0
    currency = (price_obj.get("currency") or price_obj.get("Currency") or "AED").strip()

    # Fallback to top-level
    if not price:
        price = (
            r.get("pricePerAdult") or r.get("PricePerAdult")
            or r.get("price") or r.get("Price")
            or 0
        )
    try:
        price = float(price)
    except (TypeError, ValueError):
        price = 0.0
    price_inr = to_inr(price, currency)

    # Address: full text is in address.fullAddress (HTML)
    addr_obj = r.get("address") or r.get("Address") or {}
    full_addr_raw = addr_obj.get("fullAddress") or addr_obj.get("FullAddress") or ""
    location = addr_obj.get("city") or addr_obj.get("City") or ""

    # Image: restaurantImagePath relative path OR imageInfoList[0].url
    image_path = r.get("restaurantImagePath") or r.get("RestaurantImagePath")
    if not image_path:
        img_list = r.get("imageInfoList") or r.get("ImageInfoList") or []
        if img_list and isinstance(img_list[0], dict):
            image_path = img_list[0].get("url") or img_list[0].get("Url")
    image_url = _build_image_url(image_path) if image_path else None

    # Cuisine / food type
    food_type_obj = r.get("foodType") or r.get("FoodType") or {}
    cuisine = food_type_obj.get("foodTypeName") or food_type_obj.get("FoodTypeName") or ""

    # Veg/Non-veg
    rtype = r.get("restaurantType") or r.get("RestaurantType") or {}
    veg_type = rtype.get("restaurantTypeName") or rtype.get("RestaurantTypeName") or ""

    # Rating: there's review.rating (string like "4.1") AND a separate top-level rating
    review = r.get("review") or r.get("Review") or {}
    rating = review.get("rating") or r.get("rating") or r.get("Rating")
    try:
        rating = float(rating) if rating else None
    except (TypeError, ValueError):
        rating = None

    # Hours
    hours_obj = r.get("operatingHours") or r.get("OperatingHours") or {}
    hours_str = ""
    if hours_obj:
        opening = hours_obj.get("openingTime") or hours_obj.get("OpeningTime")
        closing = hours_obj.get("closingTime") or hours_obj.get("ClosingTime")
        if opening and closing:
            hours_str = f"{opening} - {closing}"

    return {
        "restaurant_id": r.get("restaurantId") or r.get("RestaurantId"),
        "name": r.get("restaurantName") or r.get("RestaurantName"),
        "cuisine": cuisine,
        "veg_type": veg_type,
        "rating": rating,
        "location": location,
        "address": _strip_html(full_addr_raw)[:300],
        "operating_hours": hours_str,
        "price_per_adult_inr": round(price_inr, 2),
        "price_display": format_inr(price_inr),
        "currency_original": currency,
        "image_url": image_url,
        "description_short": _strip_html(r.get("description") or "")[:200],
        "seating_capacity": r.get("seatingCapacity") or r.get("SeatingCapacity"),
    }


def search_restaurants(
    destination_city: str,
    search_date: str,
    adults: int = 2,
    children: int = 0,
    max_results: int = 10,
) -> dict:
    err = validate_future_date(search_date, "search_date")
    if err:
        return err

    city = resolve_city(destination_city)
    if not city or city.get("city_id") is None:
        return {"error": True, "message": f"No city_id for {destination_city}"}

    payload = {
        "cityid": city["city_id"],
        "GuestInfo": {"Adults": adults, "Children": children},
        "SearchDate": to_mm_dd_yyyy(search_date),
    }

    client = get_client()
    resp = client.search_restaurants(payload)
    if resp.get("error"):
        return {"error": True, "message": resp.get("message"), "details": resp}

    # API-level error check
    api_err = resp.get("error")
    if api_err and isinstance(api_err, dict):
        err_msg = api_err.get("description") or api_err.get("message")
        return {"error": True, "message": f"API error: {err_msg}", "details": resp}

    # CONFIRMED SHAPE: { statusCode, error, result: { list: [...], filters, totalServices, slug }, elapsedTime }
    result = resp.get("result") or resp.get("Result") or {}
    restaurants = []
    if isinstance(result, dict):
        # The real key is 'list' (lowercase)
        restaurants = (
            result.get("list") or result.get("List")
            or result.get("restaurants") or result.get("Restaurants")
            or []
        )

    if isinstance(restaurants, dict):
        restaurants = [restaurants]

    options = [_normalize_restaurant(r) for r in restaurants]
    options.sort(key=lambda x: x["price_per_adult_inr"] or 99999999)
    options = options[:max_results]

    total = result.get("totalServices") if isinstance(result, dict) else None
    if total is None:
        total = len(restaurants)

    return {
        "search_params": {
            "destination": destination_city,
            "search_date": search_date,
            "adults": adults,
            "children": children,
        },
        "total_results": total,
        "options": options,
        "cheapest_price_inr": options[0]["price_per_adult_inr"] if options else None,
    }