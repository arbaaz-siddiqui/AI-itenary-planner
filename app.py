"""
Streamlit UI for the AI Itinerary Planner.

Run with:
    streamlit run app.py
"""
from __future__ import annotations
import logging
import uuid
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))

import streamlit as st
from langchain_core.messages import HumanMessage

import config
from agent import (
    build_agent,
    extract_assistant_text,
    extract_tool_calls,
    extract_search_options,
)
from clients import list_indian_origins, list_destinations
from mcp_server.currency import format_inr

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    force=True,
)
logging.getLogger("clients.activitylinker").setLevel(logging.DEBUG)
logging.getLogger("urllib3").setLevel(logging.WARNING)
log = logging.getLogger("app")

st.set_page_config(
    page_title="AI Itinerary Planner",
    page_icon="✈️",
    layout="wide",
)

st.markdown("""
<style>
    .option-card {
        border: 1px solid #d0d0d0;
        border-radius: 8px;
        padding: 14px;
        margin: 8px 0;
        background: #fafafa;
        height: 100%;
    }
    .option-card h4 {
        margin: 0 0 8px 0;
        font-size: 15px;
        line-height: 1.3;
    }
    .option-price {
        color: #1b5e20;
        font-weight: 700;
        font-size: 18px;
        margin: 4px 0;
    }
    .option-sub {
        color: #555;
        font-size: 12px;
        margin: 2px 0;
    }
    .option-meta {
        font-size: 11px;
        color: #777;
        margin: 6px 0 0 0;
        padding-top: 6px;
        border-top: 1px solid #e0e0e0;
    }
    .api-log-entry {
        font-family: monospace;
        font-size: 11px;
        padding: 4px;
        margin: 2px 0;
        background: #f5f5f5;
        border-radius: 3px;
    }
    .badge {
        display: inline-block;
        padding: 2px 6px;
        background: #e3f2fd;
        color: #1565c0;
        border-radius: 4px;
        font-size: 10px;
        margin-right: 4px;
    }
    .badge-green { background: #e8f5e9; color: #2e7d32; }
    .badge-amber { background: #fff8e1; color: #ef6c00; }
</style>
""", unsafe_allow_html=True)


# ── Session state init ──────────────────────────────────────────
def init_session():
    if "agent" not in st.session_state:
        config_issues = config.validate_config()
        if config_issues:
            st.error("Configuration issues:\n" + "\n".join(f"- {i}" for i in config_issues))
            st.info("Copy `.env.example` to `.env` and fill in your API keys.")
            st.stop()
        st.session_state.agent = build_agent()
    if "thread_id" not in st.session_state:
        st.session_state.thread_id = str(uuid.uuid4())
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "trip_summary" not in st.session_state:
        st.session_state.trip_summary = {
            "origin": None, "destination": None, "dates": None,
            "pax": None, "budget": None, "selections": [],
        }
    if "api_calls" not in st.session_state:
        st.session_state.api_calls = []
    if "latest_cards" not in st.session_state:
        st.session_state.latest_cards = []


init_session()


# ── Sidebar ─────────────────────────────────────────────────────
with st.sidebar:
    st.title("Trip Planner")
    st.caption("AI-powered, budget-aware travel agent")

    st.markdown("### Quick start")
    with st.form("quickstart", clear_on_submit=False):
        origin_options = [c["name"] for c in list_indian_origins()]
        dest_options = [c["name"] for c in list_destinations()]
        origin = st.selectbox(
            "From", origin_options,
            index=origin_options.index("Delhi") if "Delhi" in origin_options else 0,
        )
        destination = st.selectbox("To", dest_options, index=0)
        budget_inr = st.number_input(
            "Budget (INR)", min_value=10000, max_value=500000, value=100000, step=5000,
        )
        adults = st.number_input("Adults", min_value=1, max_value=10, value=2)
        children = st.number_input("Children", min_value=0, max_value=8, value=0)
        if st.form_submit_button("Start planning"):
            child_part = f" with {children} children" if children else ""
            seed = (
                f"I want to plan a trip from {origin} to {destination} for "
                f"{adults} adults{child_part}. My total budget is INR {budget_inr:,}. "
                f"Help me put together a great itinerary."
            )
            st.session_state.chat_history.append(("user", seed))
            st.session_state._pending_seed = seed
            st.rerun()

    st.divider()

    st.markdown("### Trip summary")
    summary = st.session_state.trip_summary
    if summary["destination"]:
        st.write(f"**Destination:** {summary['destination']}")
    if summary["origin"]:
        st.write(f"**From:** {summary['origin']}")
    if summary["dates"]:
        st.write(f"**Dates:** {summary['dates']}")
    if summary["pax"]:
        st.write(f"**Travelers:** {summary['pax']}")
    if summary["budget"]:
        st.write(f"**Budget:** {format_inr(summary['budget'])}")

    selections = summary.get("selections", [])
    if selections:
        st.markdown("**Selected:**")
        total = 0
        for sel in selections:
            st.write(f"- {sel['component']}: {sel['title']} - {format_inr(sel['price'])}")
            total += sel["price"]
        st.write(f"**Total spent:** {format_inr(total)}")
        if summary.get("budget"):
            remaining = summary["budget"] - total
            color = "green" if remaining > 0 else "red"
            st.markdown(f"**Remaining:** :{color}[{format_inr(remaining)}]")

    st.divider()
    if st.button("New trip", use_container_width=True):
        for key in ["thread_id", "chat_history", "trip_summary", "api_calls", "latest_cards"]:
            if key in st.session_state:
                del st.session_state[key]
        st.rerun()

    with st.expander("API calls (debug)", expanded=False):
        if not st.session_state.api_calls:
            st.caption("No calls yet.")
        for call in st.session_state.api_calls[-20:]:
            st.markdown(
                f'<div class="api-log-entry">'
                f'<b>{call["tool"]}</b><br>{call.get("summary", "")}'
                f'</div>',
                unsafe_allow_html=True,
            )


# ── Card renderers ──────────────────────────────────────────────
def _fmt_duration(minutes):
    """123 -> '2h 03m'."""
    if not minutes:
        return ""
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return str(minutes)
    return f"{m // 60}h {m % 60:02d}m"


def _fmt_layover(minutes):
    if not minutes or minutes == 0:
        return ""
    return f"layover {_fmt_duration(minutes)}"


def _segment_text(seg: dict) -> str:
    """Compact one-line segment text."""
    parts = []
    parts.append(f"{seg.get('from', '?')} -> {seg.get('to', '?')}")
    if seg.get("airline"):
        airline = seg["airline"]
        if seg.get("flight_number"):
            airline += f" {seg['airline_code'] or ''}{seg['flight_number']}".strip()
        parts.append(airline)
    if seg.get("departure"):
        # Just keep HH:MM if it's ISO
        dt = seg["departure"]
        if "T" in dt:
            dt = dt.split("T")[1][:5]
        parts.append(dt)
    if seg.get("duration_min"):
        parts.append(_fmt_duration(seg["duration_min"]))
    layover = _fmt_layover(seg.get("layover_min"))
    if layover:
        parts.append(layover)
    return " | ".join(parts)


def _render_flight_card(opt: dict):
    airline = opt.get("airline", "Flight")
    price = opt.get("price_display", "")
    stops = opt.get("stops", 0)
    stops_label = "Direct" if stops == 0 else f"{stops} stop" + ("s" if stops > 1 else "")
    duration = _fmt_duration(opt.get("duration_min"))
    refundable = opt.get("refundable")
    refund_badge = (
        '<span class="badge badge-green">Refundable</span>' if refundable
        else '<span class="badge badge-amber">Non-refundable</span>'
    )
    stops_badge = (
        f'<span class="badge badge-green">{stops_label}</span>' if stops == 0
        else f'<span class="badge">{stops_label}</span>'
    )

    # Build segment summaries
    outbound = opt.get("segments_outbound") or []
    return_segs = opt.get("segments_return") or []
    # Backward compat: old key
    if not outbound and not return_segs and opt.get("segments"):
        outbound = opt["segments"]

    route_html = ""
    if outbound:
        route_html += "<div class='option-sub'><b>Outbound:</b></div>"
        for s in outbound:
            route_html += f"<div class='option-sub'>{_segment_text(s)}</div>"
    if return_segs:
        route_html += "<div class='option-sub' style='margin-top:6px'><b>Return:</b></div>"
        for s in return_segs:
            route_html += f"<div class='option-sub'>{_segment_text(s)}</div>"

    st.markdown(
        f'<div class="option-card">'
        f'<h4>{airline}</h4>'
        f'<div class="option-price">{price}</div>'
        f'<div>{stops_badge}{refund_badge}</div>'
        f'<div class="option-sub" style="margin-top:6px">Total duration: {duration}</div>'
        f'{route_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_hotel_card(opt: dict):
    name = opt.get("name", "Hotel")
    price = opt.get("price_display", "")
    per_night = opt.get("per_night_display", "")
    stars_count = int(opt.get("stars", 0) or 0)
    stars = "★" * stars_count if stars_count else ""
    room_type = opt.get("room_type") or ""
    board = opt.get("board") or ""
    address = opt.get("address") or ""
    cancellation = opt.get("cancellation") or ""
    supplier = opt.get("supplier") or ""

    cancel_badge = ""
    if cancellation == "Free cancellation available":
        cancel_badge = '<span class="badge badge-green">Free cancellation</span>'
    elif cancellation == "Non-refundable":
        cancel_badge = '<span class="badge badge-amber">Non-refundable</span>'

    st.markdown(
        f'<div class="option-card">'
        f'<h4>{name}</h4>'
        f'<div class="option-sub">{stars}</div>'
        f'<div class="option-price">{price}</div>'
        f'<div class="option-sub">{per_night}/night</div>'
        f'<div class="option-sub" style="margin-top:6px"><b>Room:</b> {room_type}</div>'
        f'<div class="option-sub"><b>Board:</b> {board}</div>'
        + (f'<div class="option-sub"><b>Address:</b> {address}</div>' if address else "")
        + f'<div style="margin-top:6px">{cancel_badge}</div>'
        + (f'<div class="option-meta">Supplier: {supplier}</div>' if supplier else "")
        + '</div>',
        unsafe_allow_html=True,
    )


def _render_tour_card(opt: dict):
    name = opt.get("name", "Tour")
    price = opt.get("price_display", "")
    duration = opt.get("duration") or ""
    category = opt.get("category") or ""
    rating = opt.get("rating")
    reviews = opt.get("reviews_count")
    city = opt.get("city") or ""
    supplier = opt.get("supplier") or ""

    rating_str = ""
    if rating:
        rating_str = f"★ {rating}"
        if reviews:
            rating_str += f" ({reviews} reviews)"

    st.markdown(
        f'<div class="option-card">'
        f'<h4>{name}</h4>'
        f'<div class="option-price">{price}/adult</div>'
        + (f'<div class="option-sub">{rating_str}</div>' if rating_str else "")
        + (f'<div class="option-sub"><b>Duration:</b> {duration}</div>' if duration else "")
        + (f'<div class="option-sub"><b>Category:</b> {category}</div>' if category else "")
        + (f'<div class="option-meta">{city} | {supplier}</div>' if city or supplier else "")
        + '</div>',
        unsafe_allow_html=True,
    )


def _render_transfer_card(opt: dict):
    vehicle = opt.get("vehicle_name") or opt.get("vehicle_type", "Transfer")
    vtype = opt.get("vehicle_type", "")
    transfer_type = opt.get("transfer_type", "")
    price = opt.get("price_display", "")
    capacity = opt.get("capacity")
    luggage = opt.get("luggage_capacity")
    eta = opt.get("estimated_time") or ""
    distance = opt.get("distance_km")
    supplier = opt.get("supplier") or ""

    st.markdown(
        f'<div class="option-card">'
        f'<h4>{vehicle}</h4>'
        f'<div class="option-sub">{vtype} | {transfer_type}</div>'
        f'<div class="option-price">{price}</div>'
        + (f'<div class="option-sub"><b>Capacity:</b> {capacity} pax, {luggage} bags</div>' if capacity else "")
        + (f'<div class="option-sub"><b>ETA:</b> {eta}</div>' if eta else "")
        + (f'<div class="option-sub"><b>Distance:</b> {round(float(distance), 1)} km</div>' if distance else "")
        + (f'<div class="option-meta">{supplier}</div>' if supplier else "")
        + '</div>',
        unsafe_allow_html=True,
    )


def _render_restaurant_card(opt: dict):
    name = opt.get("name", "Restaurant")
    price = opt.get("price_display", "")
    cuisine = opt.get("cuisine") or ""
    veg = opt.get("veg_type") or ""
    rating = opt.get("rating")
    hours = opt.get("operating_hours") or ""
    location = opt.get("location") or ""

    rating_str = f"★ {rating}" if rating else ""

    st.markdown(
        f'<div class="option-card">'
        f'<h4>{name}</h4>'
        f'<div class="option-price">{price}/adult</div>'
        + (f'<div class="option-sub">{rating_str}</div>' if rating_str else "")
        + (f'<div class="option-sub"><b>Cuisine:</b> {cuisine} ({veg})</div>' if cuisine else "")
        + (f'<div class="option-sub"><b>Hours:</b> {hours}</div>' if hours else "")
        + (f'<div class="option-meta">{location}</div>' if location else "")
        + '</div>',
        unsafe_allow_html=True,
    )


def _render_visa_card(opt: dict):
    visa_type = opt.get("visa_type", "Visa")
    price = opt.get("price_display", "")
    validity = opt.get("validity", "")
    stay = opt.get("stay_duration", "")
    processing = opt.get("processing_days", "")
    entry = opt.get("entry_type") or ""
    is_evisa = opt.get("is_evisa")
    evisa_badge = '<span class="badge badge-green">e-Visa</span>' if is_evisa else ""

    st.markdown(
        f'<div class="option-card">'
        f'<h4>{visa_type}</h4>'
        f'<div>{evisa_badge}</div>'
        f'<div class="option-price">{price}/person</div>'
        + (f'<div class="option-sub"><b>Entry:</b> {entry}</div>' if entry else "")
        + (f'<div class="option-sub"><b>Stay:</b> {stay}</div>' if stay else "")
        + (f'<div class="option-sub"><b>Validity:</b> {validity}</div>' if validity else "")
        + (f'<div class="option-sub"><b>Processing:</b> {processing}</div>' if processing else "")
        + '</div>',
        unsafe_allow_html=True,
    )


def _render_card(tool_name: str, opt: dict):
    """Dispatch to the right card renderer based on tool name."""
    if "flight" in tool_name:
        _render_flight_card(opt)
    elif "hotel" in tool_name:
        _render_hotel_card(opt)
    elif "tour" in tool_name:
        _render_tour_card(opt)
    elif "transfer" in tool_name:
        _render_transfer_card(opt)
    elif "restaurant" in tool_name:
        _render_restaurant_card(opt)
    elif "visa" in tool_name:
        _render_visa_card(opt)
    else:
        st.json(opt)


def _humanize_tool(tool_name: str) -> str:
    """search_flights -> 'Flights', get_visa_info -> 'Visa Info'."""
    mapping = {
        "search_flights": "Flights",
        "search_hotels": "Hotels",
        "search_tours": "Tours & Activities",
        "search_airport_transfer_dubai": "Airport Transfers",
        "search_transfers": "Transfers",
        "search_restaurants": "Restaurants",
        "get_visa_info": "Visa Options",
        "list_packages": "Packages",
    }
    return mapping.get(tool_name, tool_name.replace("_", " ").title())


def _render_card_batch(batch: dict, batch_index: int):
    """Render one tool result with a 'Show all' expander for results beyond the top 3."""
    tool_name = batch.get("tool", "results")
    data = batch.get("data", {})
    options = data.get("options", [])
    if not options:
        return

    total = data.get("total_results", len(options))
    label = _humanize_tool(tool_name)

    st.markdown(f"#### {label} - {total} result{'s' if total != 1 else ''}")

    # Top 3 always visible
    top_3 = options[:3]
    rest = options[3:]

    cols = st.columns(3)
    for i, opt in enumerate(top_3):
        with cols[i]:
            _render_card(tool_name, opt)

    if rest:
        with st.expander(f"Show {len(rest)} more"):
            for i in range(0, len(rest), 3):
                chunk = rest[i:i + 3]
                more_cols = st.columns(3)
                for j, opt in enumerate(chunk):
                    with more_cols[j]:
                        _render_card(tool_name, opt)


# ── Main chat area ──────────────────────────────────────────────
st.title("Plan your next trip")
st.caption("Tell me where you want to go, your budget, and dates - I'll handle the rest.")

# Render chat history
for role, content in st.session_state.chat_history:
    with st.chat_message(role):
        st.markdown(content)

# Render latest tool result cards (separate from chat, below it)
if st.session_state.latest_cards:
    with st.chat_message("assistant"):
        st.markdown("**Search results:**")
        for idx, batch in enumerate(st.session_state.latest_cards):
            _render_card_batch(batch, idx)


# ── Agent invocation ────────────────────────────────────────────
def run_agent(user_text: str):
    """Send one turn to the agent and update session state."""
    agent = st.session_state.agent
    thread_id = st.session_state.thread_id

    try:
        with st.spinner("Thinking and calling APIs..."):
            response = agent.invoke(
                {"messages": [HumanMessage(content=user_text)]},
                config={"configurable": {"thread_id": thread_id}},
            )
    except Exception as e:
        log.exception("Agent error")
        st.error(f"Agent error: {e}")
        return

    reply = extract_assistant_text(response)
    st.session_state.chat_history.append(("assistant", reply))

    # Log tool calls
    calls = extract_tool_calls(response)
    for c in calls:
        if c["type"] == "call":
            args_short = ", ".join(f"{k}={v}" for k, v in list(c.get("args", {}).items())[:3])
            st.session_state.api_calls.append({
                "tool": c["tool"],
                "summary": f"call: {args_short[:120]}",
            })
        elif c["type"] == "result":
            content = c.get("content", "")
            is_error = '"error": true' in content.lower() or '"error":true' in content.lower()
            is_empty = '"options": []' in content or '"options":[]' in content
            if is_error:
                import re
                m = re.search(r'"message"\s*:\s*"([^"]+)"', content)
                msg = m.group(1)[:80] if m else "(unknown error)"
                st.session_state.api_calls.append({
                    "tool": c.get("tool", "?"),
                    "summary": f"ERROR: {msg}",
                })
            elif is_empty:
                st.session_state.api_calls.append({
                    "tool": c.get("tool", "?"),
                    "summary": "0 results",
                })
            else:
                import re
                m = re.search(r'"total_results"\s*:\s*(\d+)', content)
                count_hint = f"{m.group(1)} results" if m else "OK"
                st.session_state.api_calls.append({
                    "tool": c.get("tool", "?"),
                    "summary": count_hint,
                })

    # Extract option cards
    cards = extract_search_options(response)
    if cards:
        st.session_state.latest_cards = cards


# Pending seed from quickstart
if "_pending_seed" in st.session_state:
    seed = st.session_state._pending_seed
    del st.session_state._pending_seed
    run_agent(seed)
    st.rerun()

# Chat input
user_input = st.chat_input("Tell me about your trip...")
if user_input:
    st.session_state.chat_history.append(("user", user_input))
    st.session_state.latest_cards = []  # clear stale cards
    run_agent(user_input)
    st.rerun()