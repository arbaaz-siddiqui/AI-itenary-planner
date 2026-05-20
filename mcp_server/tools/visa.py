"""Visa info MCP tool."""
from __future__ import annotations
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from clients import get_client, resolve_country_id
from mcp_server.currency import to_inr, format_inr
from mcp_server.dates import to_mm_dd_yyyy  # <-- changed (was to_dd_mm_yyyy)

log = logging.getLogger(__name__)


def _normalize_visa_option(visa: dict, option: dict) -> dict:
    """Normalize one visa option from the nested response structure."""
    rates = option.get("visaRates") or option.get("VisaRates") or []
    price = 0
    currency = "AED"
    if rates and isinstance(rates, list):
        rate = rates[0] if isinstance(rates[0], dict) else {}
        price = (
            rate.get("totalPrice") or rate.get("TotalPrice")
            or rate.get("price") or rate.get("Price")
            or rate.get("amount") or rate.get("Amount")
            or 0
        )
        currency = rate.get("currency") or rate.get("Currency") or currency

    if not price:
        price = (
            option.get("totalPrice") or option.get("TotalPrice")
            or option.get("price") or option.get("Price")
            or 0
        )

    try:
        price = float(price)
    except (TypeError, ValueError):
        price = 0.0

    price_inr = to_inr(price, currency)

    return {
        "visa_id": option.get("visaOptionId") or option.get("VisaOptionId") or visa.get("visaId"),
        "visa_type": option.get("visaOptionName") or option.get("VisaOptionName") or visa.get("visaType"),
        "validity": option.get("validityPeriod") or option.get("ValidityPeriod"),
        "stay_duration": option.get("stayPeriod") or option.get("StayPeriod"),
        "processing_days": option.get("processingTime") or option.get("ProcessingTime"),
        "entry_type": option.get("entryType") or option.get("EntryType"),
        "is_evisa": option.get("isEvisa") or option.get("IsEvisa", False),
        "price_per_person_inr": round(price_inr, 2),
        "price_display": format_inr(price_inr),
        "currency_original": currency,
        "country_name": visa.get("countryName") or visa.get("CountryName"),
    }


def get_visa_info(
    destination_country: str = "UAE",
    nationality_country: str = "India",
    travel_date: str = None,
    adults: int = 1,
    children: int = 0,
) -> dict:
    dest_id = resolve_country_id(destination_country) or 213
    nat_id = resolve_country_id(nationality_country) or 105

    payload = {
        "countryId": dest_id,
        "nationalityId": nat_id,
        "citizenId": nat_id,
        "visaTypeId": 1,
        # API requires MM-DD-YYYY (not DD-MM-YYYY)
        "checkInDate": to_mm_dd_yyyy(travel_date) if travel_date else "",
        "guestInfo": {"adults": adults, "children": children},
        "agentMarkupType": 0,
        "agentMarkup": 0,
        "UrlPath": "/en/visas/united-arab-emirates-213",
    }

    client = get_client()
    resp = client.get_visa_info(payload)
    if resp.get("error"):
        return {"error": True, "message": resp.get("message"), "details": resp}

    # Check API-level error inside 200 response
    api_err = resp.get("error")
    if api_err and isinstance(api_err, dict):
        err_msg = api_err.get("description") or api_err.get("message")
        return {"error": True, "message": f"API error: {err_msg}", "details": resp}

    result = resp.get("result") or resp.get("Result") or {}
    visas = result.get("visas") or result.get("Visas") or []

    if not visas:
        visas = (
            resp.get("visas") or resp.get("Visas")
            or resp.get("VisaList") or resp.get("data", {}).get("visas", [])
            or []
        )

    if isinstance(visas, dict):
        visas = [visas]

    all_options = []
    for visa in visas:
        options = visa.get("options") or visa.get("Options") or []
        if isinstance(options, dict):
            options = [options]
        for opt in options:
            all_options.append(_normalize_visa_option(visa, opt))

    priced = [o for o in all_options if o["price_per_person_inr"] > 0]
    if priced:
        all_options = priced
    all_options.sort(key=lambda x: x["price_per_person_inr"] or 99999999)

    cheapest_per_person = all_options[0]["price_per_person_inr"] if all_options else None
    total_pax = adults + children
    cheapest_total = (cheapest_per_person * total_pax) if cheapest_per_person else None

    return {
        "destination_country": destination_country,
        "nationality": nationality_country,
        "adults": adults,
        "children": children,
        "total_pax": total_pax,
        "options": all_options,
        "cheapest_per_person_inr": cheapest_per_person,
        "cheapest_total_inr": cheapest_total,
        "note": "Visa is mandatory for Indian nationals visiting UAE.",
    }