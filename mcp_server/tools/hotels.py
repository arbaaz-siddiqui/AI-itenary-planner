"""Hotel search MCP tool. Wraps /api/xconnect/Availabilitywithcancellation.

CRITICAL: API requires HotelIDs to return results. Without them, returns
"No record found". We pass them from data/cities.json hotel_ids array.

Real response shape (verified):
  {
    "AvailabilityRS": {
      "Currency": "USD",
      "HotelResult": [
        {
          "HotelId": 206,
          "StartPrice": 142.22,
          "HotelOption": [
            {
              "MinPrice": 142.22,
              "SupplierName": "Dida",
              "HotelRooms": [[ {RoomTypeName, Price, MealName, ...}, ... ], ...]
            }
          ]
        }
      ]
    },
    "Error": []
  }
"""
from __future__ import annotations
import json as _json
import logging
from pathlib import Path
from typing import Optional
import sys

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from clients import get_client, resolve_city, lookup_hotel_name
from mcp_server.currency import to_inr, format_inr
from mcp_server.dates import to_mm_dd_yyyy, nights_between, validate_future_date

log = logging.getLogger(__name__)


def _dump_raw_to_disk(resp):
    try:
        samples_dir = Path(__file__).parent.parent.parent / "data" / "samples"
        samples_dir.mkdir(parents=True, exist_ok=True)
        def trunc(obj, depth=0):
            if depth > 6:
                return "...deep..."
            if isinstance(obj, list):
                return [trunc(x, depth + 1) for x in obj[:2]]
            if isinstance(obj, dict):
                return {k: trunc(v, depth + 1) for k, v in obj.items()}
            if isinstance(obj, str) and len(obj) > 300:
                return obj[:300] + "..."
            return obj
        with open(samples_dir / "HOTELS_RAW.json", "w") as f:
            _json.dump({
                "top_keys": list(resp.keys()) if isinstance(resp, dict) else None,
                "truncated": trunc(resp),
            }, f, indent=2, default=str)
    except Exception as e:
        log.warning("Could not dump raw hotel response: %s", e)


def _extract_cheapest_room(hotel: dict, response_currency: str) -> tuple:
    """Walk HotelOption[].HotelRooms[][] to find the cheapest available room.

    Returns (price, currency, room_dict) or (0, currency, None).
    """
    options = hotel.get("HotelOption") or hotel.get("hotelOption") or []
    cheapest_price = None
    cheapest_room = None
    cheapest_currency = response_currency

    for opt in options:
        rooms_outer = opt.get("HotelRooms") or opt.get("hotelRooms") or []
        # HotelRooms is a LIST OF LISTS — each inner list is one room option
        for room_combo in rooms_outer:
            # room_combo is a list (usually with 1 element); iterate
            combo_list = room_combo if isinstance(room_combo, list) else [room_combo]
            for room in combo_list:
                if not isinstance(room, dict):
                    continue
                if room.get("BookingStatus") and room["BookingStatus"] != "Available":
                    continue
                price = room.get("Price") or room.get("price") or 0
                try:
                    price = float(price)
                except (TypeError, ValueError):
                    price = 0.0
                if price <= 0:
                    continue
                room_currency = (
                    room.get("SupplierCurrency") or room.get("supplierCurrency")
                    or room.get("Currency") or response_currency
                )
                if cheapest_price is None or price < cheapest_price:
                    cheapest_price = price
                    cheapest_room = room
                    cheapest_currency = room_currency

    # Fall back to StartPrice / MinPrice if no rooms parsed
    if cheapest_price is None:
        cheapest_price = (
            hotel.get("StartPrice") or hotel.get("startPrice")
            or (options[0].get("MinPrice") if options else 0)
            or 0
        )
        try:
            cheapest_price = float(cheapest_price)
        except (TypeError, ValueError):
            cheapest_price = 0.0

    return cheapest_price, cheapest_currency, cheapest_room


def _normalize_hotel(hotel: dict, nights: int, response_currency: str) -> dict:
    hotel_id = hotel.get("HotelId") or hotel.get("hotelId")
    name = lookup_hotel_name(hotel_id) or f"Hotel {hotel_id}"

    cheapest_price, currency, room = _extract_cheapest_room(hotel, response_currency)

    # Per-night
    per_night_orig = (cheapest_price / nights) if nights > 0 else cheapest_price

    total_inr = to_inr(cheapest_price, currency)
    per_night_inr = to_inr(per_night_orig, currency)

    # Room display details
    room_type = ""
    board = ""
    cancellation_summary = ""
    if room:
        room_type = room.get("RoomTypeName") or room.get("roomTypeName") or ""
        board = (
            room.get("MappedMealName") or room.get("mappedMealName")
            or room.get("MealName") or room.get("mealName") or ""
        )
        cancel_policies = room.get("CancellationPolicy") or room.get("cancellationPolicy") or []
        if cancel_policies:
            free_cancel = any(
                p.get("CancellationPrice", 0) == 0 for p in cancel_policies if isinstance(p, dict)
            )
            cancellation_summary = "Free cancellation available" if free_cancel else "Non-refundable"

    # Supplier
    supplier = ""
    options = hotel.get("HotelOption") or []
    if options:
        supplier = options[0].get("SupplierName") or options[0].get("supplierName") or ""

    return {
        "hotel_id": hotel_id,
        "name": name,
        "stars": hotel.get("StarRating") or hotel.get("starRating") or 0,
        "address": hotel.get("Address") or hotel.get("address") or "Dubai, UAE",
        "location": "Dubai",
        "price_total_inr": round(total_inr, 2),
        "price_per_night_inr": round(per_night_inr, 2),
        "price_display": format_inr(total_inr),
        "per_night_display": format_inr(per_night_inr),
        "currency_original": currency.strip() if isinstance(currency, str) else currency,
        "price_original_total": cheapest_price,
        "image_url": None,  # API doesn't return images on this endpoint
        "room_type": room_type,
        "board": board,
        "supplier": supplier,
        "cancellation": cancellation_summary,
    }


def search_hotels(
    destination_city: str,
    check_in: str,
    check_out: str,
    adults: int = 2,
    children: int = 0,
    child_ages: Optional[list[int]] = None,
    nationality: str = "India",
    min_stars: int = 1,
    max_stars: int = 5,
    max_results: int = 10,
    hotel_ids: Optional[list[int]] = None,
) -> dict:
    """Search hotels in a city.

    NOTE: The API requires HotelIDs. Uses curated list from data/cities.json
    unless hotel_ids is explicitly passed.
    """
    err = validate_future_date(check_in, "check_in")
    if err:
        return err
    err = validate_future_date(check_out, "check_out")
    if err:
        return err

    city = resolve_city(destination_city)
    if not city or city.get("city_id") is None:
        return {"error": True, "message": f"No city_id known for {destination_city}"}

    nights = nights_between(check_in, check_out)
    if nights <= 0:
        return {"error": True, "message": "check_out must be after check_in"}

    if hotel_ids is None:
        hotel_ids = city.get("hotel_ids") or []

    if not hotel_ids:
        return {
            "error": True,
            "message": (
                f"No HotelIDs configured for {destination_city}. "
                f"Add 'hotel_ids' array to data/cities.json for this city."
            ),
        }

    hotel_ids_str = ",".join(str(h) for h in hotel_ids)
    child_ages = child_ages or []

    payload = {
        "Token": "",
        "Request": {
            "Rooms": [{
                "RoomNo": 1,
                "NoofAdults": adults,
                "NoOfChild": children,
                "ChildAge": child_ages,
            }],
            "CityID": str(city["city_id"]),
            "CheckInDate": to_mm_dd_yyyy(check_in),
            "CheckOutDate": to_mm_dd_yyyy(check_out),
            "NoofNights": str(nights),
            "Nationality": nationality,
            "Filters": {
                "IsRecommendedOnly": "0",
                "IsShowRooms": "1",
                "IsOnlyAvailable": "1",
                "StarRating": {"Min": min_stars, "Max": max_stars},
                "HotelIDs": hotel_ids_str,
            },
        },
        "AdvancedOptions": {
            "Currency": "AED",
            "CustomerIpAddress": "111",
            "HotelName": "",
        },
        "IsMobile": 1,
        "IsSearch": 1,
    }

    client = get_client()
    resp = client.search_hotels(payload)
    _dump_raw_to_disk(resp)

    if resp.get("error"):
        return {"error": True, "message": resp.get("message"), "details": resp}

    api_errors = resp.get("Error") or resp.get("error") or []
    if api_errors and isinstance(api_errors, list) and len(api_errors) > 0:
        err_obj = api_errors[0]
        if isinstance(err_obj, dict):
            err_msg = err_obj.get("description") or err_obj.get("Description") or err_obj.get("code")
            return {"error": True, "message": f"API error: {err_msg}", "details": resp}

    # CONFIRMED REAL SHAPE: AvailabilityRS.HotelResult[]
    avail = resp.get("AvailabilityRS") or resp.get("availabilityRS") or {}
    if not isinstance(avail, dict):
        avail = {}

    response_currency = avail.get("Currency") or avail.get("currency") or "USD"
    hotels = (
        avail.get("HotelResult") or avail.get("hotelResult")
        or avail.get("Hotels") or avail.get("hotels")
        or []
    )

    if isinstance(hotels, dict):
        hotels = [hotels]

    options = [_normalize_hotel(h, nights, response_currency) for h in hotels]
    # Sort: priced first, by price asc
    options.sort(key=lambda x: (x["price_total_inr"] == 0, x["price_total_inr"]))
    options = options[:max_results]
    cheapest = next((o["price_total_inr"] for o in options if o["price_total_inr"] > 0), None)

    return {
        "search_params": {
            "destination": destination_city,
            "check_in": check_in,
            "check_out": check_out,
            "nights": nights,
            "adults": adults,
            "children": children,
            "stars": f"{min_stars}-{max_stars}",
            "hotel_ids_searched": len(hotel_ids),
        },
        "total_results": avail.get("Count") or len(hotels),
        "options": options,
        "cheapest_price_inr": cheapest,
        "nights": nights,
        "response_currency": response_currency,
    }