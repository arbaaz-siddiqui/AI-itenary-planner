"""Transfer MCP tool."""
from __future__ import annotations
import json as _json
import logging
from pathlib import Path
from typing import Optional
import sys

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from clients import get_client, DUBAI_AIRPORT
from mcp_server.currency import to_inr, format_inr

log = logging.getLogger(__name__)


def _dump_raw_to_disk(resp):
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
        with open(samples_dir / "TRANSFERS_RAW.json", "w") as f:
            _json.dump({
                "top_keys": list(resp.keys()) if isinstance(resp, dict) else None,
                "truncated": trunc(resp),
            }, f, indent=2, default=str)
    except Exception as e:
        log.warning("Could not dump raw transfer response: %s", e)


def _build_image_url(path: str):
    if not path:
        return None
    if path.startswith("http"):
        return path
    return "https://apiv2.activitylinker.com/uploads/" + path.lstrip("/")


def _normalize_transfer(t: dict) -> dict:
    """Confirmed real shape: vehicleName, vehicleType, transferType, capacity,
    luggageCapacity, distanceKM, estimatedTime, totalPrice, currencyCode, etc."""
    price = (
        t.get("totalPrice") or t.get("TotalPrice")
        or t.get("price") or t.get("Price")
        or t.get("rate") or t.get("finalRate")
        or 0
    )
    try:
        price = float(price)
    except (TypeError, ValueError):
        price = 0.0
    currency = t.get("currencyCode") or t.get("currency") or t.get("Currency") or "AED"
    price_inr = to_inr(price, currency)

    image_path = t.get("imagePath") or t.get("ImagePath")
    image_url = _build_image_url(image_path) if image_path else None

    return {
        "transfer_id": t.get("uniqueKey") or t.get("UniqueKey"),
        "vehicle_name": t.get("vehicleName") or t.get("VehicleName"),
        "vehicle_type": t.get("vehicleType") or t.get("VehicleType"),
        "transfer_type": t.get("transferType") or t.get("TransferType"),  # Private / Sharing / Unit
        "capacity": t.get("capacity") or t.get("Capacity"),
        "luggage_capacity": t.get("luggageCapacity") or t.get("LuggageCapacity"),
        "distance_km": t.get("distanceKM") or t.get("distanceKm"),
        "estimated_time": t.get("estimatedTime") or t.get("EstimatedTime"),
        "fuel_type": t.get("fuelType"),
        "price_inr": round(price_inr, 2),
        "price_display": format_inr(price_inr),
        "currency_original": currency,
        "image_url": image_url,
        "supplier": t.get("supplierName"),
        "policy": t.get("policyName"),
        "unique_key": t.get("uniqueKey"),
    }


def search_transfers(
    from_lat: float,
    from_lng: float,
    to_lat: float,
    to_lng: float,
    departure_date: str,
    departure_time: str = "10:00:00",
    return_date: Optional[str] = None,
    return_time: str = "10:00:00",
    adults: int = 1,
    from_place_id: str = "",
    to_place_id: str = "",
    from_type: str = "A",
    to_type: str = "O",
    max_results: int = 10,
) -> dict:
    payload = {
        "fromLongitude": from_lng,
        "fromLatitude": from_lat,
        "toLongitude": to_lng,
        "toLatitude": to_lat,
        "departureDate": departure_date,
        "departureTime": departure_time,
        "returnDate": return_date or "",
        "returnTime": return_time,
        "isRoundTrip": 1 if return_date else 0,
        "fromType": from_type,
        "toType": to_type,
        "fromPlaceId": from_place_id,
        "toPlaceId": to_place_id,
        "TransferRateTypes": [{
            "TransferRateTypeId": 1,
            "Count": adults,
            "transferRateTypeName": "Adult",
        }],
        "agtMkp": 0,
        "agtMkpType": 0,
    }

    client = get_client()
    resp = client.search_transfers(payload)
    _dump_raw_to_disk(resp)

    if resp.get("error") is True:
        return {"error": True, "message": resp.get("message"), "details": resp}

    api_err = resp.get("error") if isinstance(resp, dict) else None
    if api_err and isinstance(api_err, dict):
        err_msg = api_err.get("description") or api_err.get("message")
        return {"error": True, "message": f"API error: {err_msg}", "details": resp}

    # CONFIRMED SHAPE: result is a LIST directly (not a dict)
    result = resp.get("result") or resp.get("Result")
    transfers = []
    if isinstance(result, list):
        transfers = result
    elif isinstance(result, dict):
        transfers = (
            result.get("list") or result.get("transfers") or result.get("Transfers")
            or result.get("transferList") or result.get("TransferList")
            or []
        )

    options = [_normalize_transfer(t) for t in transfers]
    # Filter out price=0 (not bookable / sold out)
    options = [o for o in options if o["price_inr"] > 0]
    options.sort(key=lambda x: x["price_inr"])
    options = options[:max_results]

    return {
        "search_params": {
            "departure_date": departure_date,
            "round_trip": bool(return_date),
            "adults": adults,
        },
        "total_results": len(transfers),
        "options": options,
        "cheapest_price_inr": options[0]["price_inr"] if options else None,
    }


def search_airport_transfer_dubai(
    hotel_lat: float,
    hotel_lng: float,
    arrival_date: str,
    arrival_time: str = "10:00:00",
    return_date: Optional[str] = None,
    return_time: str = "10:00:00",
    adults: int = 1,
) -> dict:
    return search_transfers(
        from_lat=DUBAI_AIRPORT["lat"],
        from_lng=DUBAI_AIRPORT["lng"],
        to_lat=hotel_lat,
        to_lng=hotel_lng,
        from_place_id=DUBAI_AIRPORT["place_id"],
        departure_date=arrival_date,
        departure_time=arrival_time,
        return_date=return_date,
        return_time=return_time,
        adults=adults,
        from_type="A",
        to_type="O",
    )