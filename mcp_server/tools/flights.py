"""Flight search MCP tool. Wraps /api/Flight/search."""
from __future__ import annotations
import logging
from pathlib import Path
from typing import Optional
import sys

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from clients import get_client, resolve_iata
from mcp_server.currency import to_inr, format_inr
from mcp_server.dates import to_dd_mm_yyyy, validate_future_date

log = logging.getLogger(__name__)

# Currencies we trust for real flight prices (others are test/mock data)
SUPPORTED_CURRENCIES = {"INR", "AED", "USD", "EUR", "GBP", "SGD"}


def _extract_segment(segment: dict) -> dict:
    return {
        "from": segment.get("departureAirportLocationCode"),
        "from_city": segment.get("departureAirportCity"),
        "to": segment.get("arrivalAirportLocationCode"),
        "to_city": segment.get("arrivalAirportCity"),
        "departure": segment.get("departureDateTime"),
        "arrival": segment.get("arrivalDateTime"),
        "airline": segment.get("marketingAirlineName") or segment.get("marketingAirlineCode"),
        "airline_code": segment.get("marketingAirlineCode") or segment.get("airLineCode"),
        "flight_number": segment.get("flightNumber"),
        "duration_min": segment.get("journeyDuration"),
        "cabin": segment.get("cabinClassText") or segment.get("cabinClass"),
        "layover_min": segment.get("layoverTimeInMinute"),
    }


def _summarize_route(segments: list) -> str:
    """Build a short route description: 'DEL → KWI → DXB' style."""
    if not segments:
        return ""
    points = []
    for i, s in enumerate(segments):
        if i == 0:
            points.append(s.get("from") or "?")
        points.append(s.get("to") or "?")
    return " → ".join(points)


def _normalize_offer(offer: dict) -> Optional[dict]:
    pricing_info = offer.get("airItineraryPricingInfo") or {}
    itin_total = pricing_info.get("itinTotalFare") or {}
    total_fare_obj = itin_total.get("totalFare") or {}

    total = total_fare_obj.get("amount") or 0
    currency = total_fare_obj.get("currencyCode") or "AED"

    try:
        total = float(total)
    except (TypeError, ValueError):
        total = 0.0

    # Skip exotic test currencies that pollute results
    if currency.upper() not in SUPPORTED_CURRENCIES:
        return None

    total_inr = to_inr(total, currency)

    # Build outbound + return segments
    outbound_segments = []
    return_segments = []
    od_options = offer.get("originDestinationOptions") or []
    for i, od in enumerate(od_options):
        flight_segs = od.get("flightSegments") or []
        if isinstance(flight_segs, dict):
            flight_segs = [flight_segs]
        for seg in flight_segs:
            normalized_seg = _extract_segment(seg)
            # API marks direction on segment; otherwise use od index
            seg_dir = seg.get("direction")
            if seg_dir == 0 or (seg_dir is None and i == 0):
                outbound_segments.append(normalized_seg)
            else:
                return_segments.append(normalized_seg)

    all_segments = outbound_segments + return_segments
    airline_names = sorted({s["airline"] for s in all_segments if s.get("airline")})

    # "Stops" = stops per direction, max of the two
    outbound_stops = max(0, len(outbound_segments) - 1)
    return_stops = max(0, len(return_segments) - 1)
    stops = max(outbound_stops, return_stops)

    refundable_raw = pricing_info.get("isRefundable") or offer.get("isRefundable") or "No"
    refundable = str(refundable_raw).lower() in ("yes", "true", "1")

    return {
        "fare_source_code": pricing_info.get("fareSourceCode") or offer.get("fareSourceCode"),
        "itinerary_source_code": offer.get("itinerarySourceCode"),
        "airline": ", ".join(airline_names) if airline_names else "Unknown",
        "price_inr": round(total_inr, 2),
        "price_display": format_inr(total_inr),
        "currency_original": currency,
        "price_original": total,
        "stops": stops,
        "route_outbound": _summarize_route(outbound_segments),
        "route_return": _summarize_route(return_segments),
        "segments_outbound": outbound_segments,
        "segments_return": return_segments,
        "duration_min": sum(s.get("duration_min", 0) or 0 for s in all_segments),
        "refundable": refundable,
        "direction": offer.get("directionInd"),
        "provider": offer.get("providerName"),
    }


def search_flights(
    origin_city: str,
    destination_city: str,
    departure_date: str,
    adults: int = 1,
    children: int = 0,
    child_ages: Optional[list[int]] = None,
    return_date: Optional[str] = None,
    cabin: str = "Y",
    max_stops: int = 2,
    max_results: int = 10,
) -> dict:
    err = validate_future_date(departure_date, "departure_date")
    if err:
        return err
    if return_date:
        err = validate_future_date(return_date, "return_date")
        if err:
            return err

    origin_iata = resolve_iata(origin_city)
    dest_iata = resolve_iata(destination_city)
    if not origin_iata or not dest_iata:
        return {
            "error": True,
            "message": f"Could not resolve airports for {origin_city} -> {destination_city}",
        }

    child_ages = child_ages or []
    child_age_str = ",".join(str(a) for a in child_ages) if child_ages else ""

    od_info = [{
        "DepartureDateTime": to_dd_mm_yyyy(departure_date),
        "OriginLocationCode": origin_iata,
        "DestinationLocationCode": dest_iata,
    }]
    if return_date:
        od_info.append({
            "DepartureDateTime": to_dd_mm_yyyy(return_date),
            "OriginLocationCode": dest_iata,
            "DestinationLocationCode": origin_iata,
        })

    pax = [{"Code": "ADT", "Quantity": adults}]
    if children > 0:
        pax.append({"Code": "CHD", "Quantity": children})

    trip_type_str = "Return" if return_date else "OneWay"
    trip_type_num = "2" if return_date else "1"

    payload = {
        "AirTripType": trip_type_str,
        "airTripType": trip_type_str,
        "TripType": trip_type_str,
        "tripType": trip_type_str,
        "JourneyType": trip_type_num,
        "journeyType": trip_type_num,
        "OriginDestinationInformations": od_info,
        "TravelPreferences": {
            "MaxStopsQuantity": str(max_stops),
            "CabinPreference": cabin,
            "AirTripType": trip_type_str,
            "airTripType": trip_type_str,
            "TripType": trip_type_str,
        },
        "PricingSourceType": "all",
        "PassengerTypeQuantities": pax,
        "childAge": child_age_str,
        "infantAge": "",
        "Target": "test",
        "agentID": 0,
        "rateCategoryId": 0,
        "supplierTime": "6",
        "supplierId": 0,
        "suppliers": [],
        "isMobile": 0,
        "AirlineName": "",
    }

    client = get_client()
    resp = client.search_flights(payload)

    if resp.get("error") is True:
        return {"error": True, "message": resp.get("message"), "details": resp}

    if resp.get("success") is False:
        err_list = resp.get("error") or []
        if err_list and isinstance(err_list, list) and isinstance(err_list[0], dict):
            err_msg = err_list[0].get("description") or err_list[0].get("code")
            return {"error": True, "message": f"API error: {err_msg}", "details": resp}

    data = resp.get("data") or {}
    pricing = (
        data.get("pricedItineraries") or data.get("PricedItineraries")
        or resp.get("pricedItineraries") or resp.get("PricedItineraries")
        or []
    )

    raw_options = [_normalize_offer(o) for o in pricing]
    options = [o for o in raw_options if o is not None and o["price_inr"] > 0]
    options.sort(key=lambda x: x["price_inr"])

    # Filter unrealistically cheap (likely test data)
    realistic = [o for o in options if o["price_inr"] >= 3000]
    if realistic:
        options = realistic

    options = options[:max_results]

    return {
        "search_params": {
            "origin": origin_city,
            "destination": destination_city,
            "departure_date": departure_date,
            "return_date": return_date,
            "adults": adults,
            "children": children,
        },
        "total_results": len(pricing),
        "options": options,
        "cheapest_price_inr": options[0]["price_inr"] if options else None,
        "conversation_id": resp.get("conversationId") or resp.get("ConversationId"),
    }