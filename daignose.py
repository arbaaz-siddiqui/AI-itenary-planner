"""
End-to-end diagnostic for all 7 API tools.

Hits each ActivityLinker endpoint with realistic Delhi→Dubai test data
and reports:
  - Whether the request succeeded (HTTP-level)
  - Whether the response shape was understood (normalizer-level)
  - Saves raw responses to data/samples/<tool>.json

Run from project root:
    python diagnose.py            # normal
    python diagnose.py --verbose  # also logs full HTTP request/response
"""
from __future__ import annotations
import json
import logging
import sys
import traceback
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import config
from mcp_server.tools.flights import search_flights
from mcp_server.tools.hotels import search_hotels
from mcp_server.tools.tours import search_tours
from mcp_server.tools.transfers import search_airport_transfer_dubai
from mcp_server.tools.restaurants import search_restaurants
from mcp_server.tools.visa import get_visa_info
from mcp_server.tools.packages import list_packages


SAMPLES_DIR = Path(__file__).parent / "data" / "samples"
SAMPLES_DIR.mkdir(parents=True, exist_ok=True)


def _color(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m"


def ok(msg):    print(_color(f"  ✓ {msg}", "32"))
def warn(msg):  print(_color(f"  ⚠ {msg}", "33"))
def fail(msg):  print(_color(f"  ✗ {msg}", "31"))
def info(msg):  print(_color(f"  ℹ {msg}", "36"))
def header(name):
    print()
    print(_color(f"━━━ {name} " + "━" * (60 - len(name)), "36"))


def save_sample(name: str, data):
    """Save the raw response so we can inspect it."""
    path = SAMPLES_DIR / f"{name}.json"
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)
    print(f"    saved → data/samples/{name}.json")


def diagnose_tool(name: str, fn, **kwargs):
    """Run one tool, classify the result, save sample."""
    header(name)
    print(f"  args: {kwargs}")
    try:
        result = fn(**kwargs)
    except Exception as e:
        fail(f"EXCEPTION: {type(e).__name__}: {e}")
        traceback.print_exc()
        return {"status": "exception", "error": str(e)}

    save_sample(name, result)

    # Tool returned an error dict
    if isinstance(result, dict) and result.get("error"):
        fail(f"TOOL RETURNED ERROR")
        msg = result.get("message") or result.get("server_message")
        if msg:
            fail(f"    message: {msg}")
        if result.get("status_code"):
            fail(f"    HTTP status: {result['status_code']}")
        if result.get("url"):
            info(f"    url: {result['url']}")
        # Nested 'details' (from older error shapes)
        if "details" in result and isinstance(result["details"], dict):
            d = result["details"]
            sm = d.get("server_message") or d.get("message")
            if sm and sm != msg:
                fail(f"    nested message: {sm}")
            if d.get("body"):
                body = d["body"]
                body_str = json.dumps(body) if isinstance(body, (dict, list)) else str(body)
                fail(f"    body (300 chars): {body_str[:300]}")
        # Top-level body
        if result.get("body"):
            body = result["body"]
            body_str = json.dumps(body) if isinstance(body, (dict, list)) else str(body)
            fail(f"    body (300 chars): {body_str[:300]}")
        return {"status": "api_error", "result": result}

    if isinstance(result, dict):
        options = result.get("options")
        if options is None:
            warn(f"No 'options' key. Top-level keys: {list(result.keys())[:8]}")
            return {"status": "shape_mismatch", "result": result}
        if len(options) == 0:
            warn(f"options=[] (empty). total_results={result.get('total_results', '?')}")
            warn("  → API likely returned data but normalizer couldn't parse the shape")
            return {"status": "empty_normalized", "result": result}
        ok(f"Got {len(options)} options. Cheapest: {options[0].get('price_display', '?')}")
        ok(f"Sample option keys: {list(options[0].keys())[:6]}")
        return {"status": "ok", "result": result}

    warn(f"Unexpected return type: {type(result)}")
    return {"status": "unknown", "result": result}


def main():
    print(_color("\n╔═══════════════════════════════════════════════╗", "36"))
    print(_color("║   ActivityLinker API Diagnostic Tool         ║", "36"))
    print(_color("╚═══════════════════════════════════════════════╝\n", "36"))

    print(f"Base URL:  {config.ACTIVITYLINKER_BASE_URL}")
    print(f"Token:     {'set ('+str(len(config.ACTIVITYLINKER_TOKEN))+' chars)' if config.ACTIVITYLINKER_TOKEN else 'MISSING'}")
    print(f"Tenant:    {config.ACTIVITYLINKER_TENANT_ID}")

    issues = config.validate_config()
    if issues:
        for i in issues:
            fail(i)
        print("\nFix .env then re-run.")
        sys.exit(1)

    # JWT decode
    try:
        import base64
        token = config.ACTIVITYLINKER_TOKEN
        payload_b64 = token.split(".")[1]
        payload_b64 += "=" * (4 - len(payload_b64) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(payload_b64))
        exp = decoded.get("exp")
        if exp:
            exp_dt = datetime.fromtimestamp(exp)
            days_left = (exp_dt - datetime.now()).days
            if days_left < 0:
                fail(f"Token EXPIRED on {exp_dt.date()} ({-days_left} days ago)")
            elif days_left < 7:
                warn(f"Token expires soon: {exp_dt.date()} ({days_left} days left)")
            else:
                ok(f"Token valid until {exp_dt.date()} ({days_left} days left)")
        jwt_tenant = decoded.get("tenantId")
        if jwt_tenant and jwt_tenant != config.ACTIVITYLINKER_TENANT_ID:
            warn(f"JWT tenant ({jwt_tenant}) != configured tenant ({config.ACTIVITYLINKER_TENANT_ID})")
    except Exception as e:
        warn(f"Couldn't decode JWT: {e}")

    # Test dates: 60 days out, 4-night stay
    check_in = (datetime.now() + timedelta(days=60)).strftime("%Y-%m-%d")
    check_out = (datetime.now() + timedelta(days=64)).strftime("%Y-%m-%d")
    print(f"\nTest window: {check_in} → {check_out}")

    results = {}

    results["visa"] = diagnose_tool(
        "VISA", get_visa_info,
        destination_country="UAE", nationality_country="India",
        travel_date=check_in, adults=2,
    )

    results["flights"] = diagnose_tool(
        "FLIGHTS", search_flights,
        origin_city="Delhi", destination_city="Dubai",
        departure_date=check_in, return_date=check_out,
        adults=2, max_results=5,
    )

    results["hotels"] = diagnose_tool(
        "HOTELS", search_hotels,
        destination_city="Dubai",
        check_in=check_in, check_out=check_out,
        adults=2, max_results=5,
    )

    results["tours"] = diagnose_tool(
        "TOURS", search_tours,
        destination_city="Dubai", travel_date=check_in, max_results=5,
    )

    results["transfers"] = diagnose_tool(
        "TRANSFERS", search_airport_transfer_dubai,
        hotel_lat=25.2048, hotel_lng=55.2708,
        arrival_date=check_in, return_date=check_out, adults=2,
    )

    results["restaurants"] = diagnose_tool(
        "RESTAURANTS", search_restaurants,
        destination_city="Dubai", search_date=check_in,
        adults=2, max_results=5,
    )

    results["packages"] = diagnose_tool(
        "PACKAGES", list_packages,
        destination_city="Dubai",
        check_in=check_in, check_out=check_out,
        adults=2, max_results=5,
    )

    # Summary
    print()
    print(_color("━━━ SUMMARY " + "━" * 56, "36"))
    counts = {"ok": 0, "empty_normalized": 0, "shape_mismatch": 0, "api_error": 0, "exception": 0}
    for tool, res in results.items():
        status = res["status"]
        counts[status] = counts.get(status, 0) + 1
        icon = {"ok": "✓", "empty_normalized": "⚠", "shape_mismatch": "⚠",
                "api_error": "✗", "exception": "✗"}.get(status, "?")
        color = {"ok": "32", "empty_normalized": "33", "shape_mismatch": "33",
                 "api_error": "31", "exception": "31"}.get(status, "0")
        print(_color(f"  {icon} {tool:14} {status}", color))

    print()
    print(f"  Working tools:           {counts.get('ok', 0)} / 7")
    print(f"  API errors (auth/req):   {counts.get('api_error', 0) + counts.get('exception', 0)}")
    print(f"  Shape/normalizer issues: {counts.get('empty_normalized', 0) + counts.get('shape_mismatch', 0)}")
    print()

    api_errors = counts.get("api_error", 0) + counts.get("exception", 0)
    shape_issues = counts.get("empty_normalized", 0) + counts.get("shape_mismatch", 0)

    if api_errors > 0:
        print(_color("→ API ERRORS detected. Check the printed messages above.", "31"))
        print("  Common causes: token issue, wrong payload field, missing required header.")

    if shape_issues > 0:
        print(_color("→ SHAPE MISMATCH detected. The API responds but normalizers", "33"))
        print(_color("  can't find the options. To fix:", "33"))
        print("    1. Open the saved sample files in data/samples/")
        print("    2. Find where the actual options live in the JSON")
        print("    3. Patch the _normalize_* function in mcp_server/tools/<name>.py")

    if counts.get("ok", 0) == 7:
        print(_color("✓ All tools working!", "32"))

    print()


if __name__ == "__main__":
    if "--verbose" in sys.argv or "-v" in sys.argv:
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        print(_color("(verbose mode: full HTTP request/response will be logged)\n", "36"))
    else:
        logging.basicConfig(
            level=logging.INFO,
            format="%(levelname)s %(name)s: %(message)s",
        )
        logging.getLogger("urllib3").setLevel(logging.WARNING)
    main()