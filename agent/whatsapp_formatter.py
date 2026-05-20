"""Format agent responses for WhatsApp delivery.

Two things this module does:
1. Extract ONLY the latest assistant message (not all of them - that caused
   the bot to repeat itself across turns).
2. Optionally append structured tool-result summaries IF the agent's text
   didn't already cover them.
"""
from __future__ import annotations
import json
import logging
import re
from langchain_core.messages import AIMessage, ToolMessage

log = logging.getLogger(__name__)

MAX_CHUNK_CHARS = 1400


def format_response_for_whatsapp(agent_response: dict) -> list[str]:
    """Return WhatsApp-ready message chunks for the agent's response.

    Strategy:
    - Find the LAST AIMessage with text content - that's the agent's reply.
    - If the agent's text doesn't already enumerate options, append concise
      summaries of tool results (numbered lists).
    - Chunk to fit WhatsApp's character limit.
    """
    messages = agent_response.get("messages", [])

    # Step 1: get the latest assistant text only
    latest_text = _extract_latest_ai_text(messages)
    if not latest_text:
        latest_text = "(Sorry, I couldn't generate a reply. Try 'reset' to start over.)"

    # Step 2: figure out which tool results from this turn aren't already covered
    # in the agent's text - if not covered, summarize them so the user sees options.
    summaries = _summarize_uncovered_tool_results(messages, latest_text)

    # Step 3: combine. Tool summaries go AFTER the agent's text, separated by a blank line.
    combined = latest_text.strip()
    if summaries:
        combined += "\n\n" + "\n\n".join(summaries)

    return _chunk_for_whatsapp(combined)


def _extract_latest_ai_text(messages) -> str:
    """Walk messages from the end, return the text of the most recent AIMessage."""
    for msg in reversed(messages):
        if not isinstance(msg, AIMessage):
            continue
        content = msg.content
        # String content
        if isinstance(content, str):
            stripped = content.strip()
            if stripped:
                return stripped
        # List of blocks (Anthropic format)
        elif isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    t = (block.get("text") or "").strip()
                    if t:
                        parts.append(t)
            if parts:
                return "\n\n".join(parts)
    return ""


def _summarize_uncovered_tool_results(messages, agent_text: str) -> list[str]:
    """Find tool results from the latest turn and summarize ones the agent
    didn't already lay out as numbered options.

    Heuristic: if the agent's text contains 'Flight 1' or '1)' or '1.' followed
    by a likely airline word, assume flights are covered. Same for hotels/tours.
    """
    # Find tool results from the most recent burst (after the last user message)
    last_user_idx = -1
    from langchain_core.messages import HumanMessage
    for i, m in enumerate(messages):
        if isinstance(m, HumanMessage):
            last_user_idx = i

    recent_tool_results = {}
    for m in messages[last_user_idx + 1:]:
        if isinstance(m, ToolMessage):
            content = m.content
            try:
                data = json.loads(content) if isinstance(content, str) else content
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict) and isinstance(data.get("options"), list) and data["options"]:
                tool = getattr(m, "name", "tool")
                recent_tool_results[tool] = data  # last result for each tool wins

    if not recent_tool_results:
        return []

    text_lower = agent_text.lower()
    summaries = []

    for tool, data in recent_tool_results.items():
        category = _tool_category(tool)
        if not category:
            continue

        # Skip if agent already presented options for this category
        if _agent_already_listed(category, text_lower):
            continue

        block = _format_options_block(tool, data)
        if block:
            summaries.append(block)

    return summaries


def _tool_category(tool: str) -> str:
    if "flight" in tool:
        return "flight"
    if "hotel" in tool:
        return "hotel"
    if "tour" in tool:
        return "tour"
    if "transfer" in tool:
        return "transfer"
    if "restaurant" in tool:
        return "restaurant"
    if "visa" in tool:
        return "visa"
    return ""


def _agent_already_listed(category: str, text_lower: str) -> bool:
    """Did the agent's text already include numbered options for this category?"""
    keywords = {
        "flight": ["flight", "airways", "airline", "emirates", "spicejet", "kuwait", "gulf air"],
        "hotel": ["hotel", "citymax", "rove", "room", "stay"],
        "tour": ["tour", "safari", "desert", "burj"],
        "transfer": ["transfer", "pickup", "airport pickup", "vehicle"],
        "restaurant": ["restaurant", "dining", "khana"],
        "visa": ["visa", "uae tourist"],
    }
    category_words = keywords.get(category, [])
    if not any(w in text_lower for w in category_words):
        return False
    # Looks like a numbered list present?
    return bool(re.search(r"\b1[\.\)]\s", text_lower)) or bool(re.search(r"\boption\s*1\b", text_lower))


# ── Per-tool formatters (called only when agent didn't enumerate) ──────────


def _format_options_block(tool: str, data: dict) -> str:
    options = data.get("options", [])[:3]
    if not options:
        return ""
    if "flight" in tool:
        return _format_flights(options, data)
    if "hotel" in tool:
        return _format_hotels(options, data)
    if "tour" in tool:
        return _format_tours(options, data)
    if "transfer" in tool:
        return _format_transfers(options, data)
    if "restaurant" in tool:
        return _format_restaurants(options, data)
    if "visa" in tool:
        return _format_visas(options, data)
    return ""


def _format_flights(options, data):
    lines = ["✈️ *Flights:*"]
    for i, o in enumerate(options, 1):
        airline = o.get("airline", "?")
        price = o.get("price_display", "?")
        stops = o.get("stops", 0)
        stops_str = "direct" if stops == 0 else f"{stops} stop" + ("s" if stops > 1 else "")
        dur = o.get("duration_min", 0)
        dur_str = f"{dur // 60}h {dur % 60:02d}m" if dur else ""
        route = o.get("route_outbound") or ""
        line = f"{i}) {airline} {price} — {stops_str}"
        if dur_str:
            line += f", {dur_str}"
        if route:
            line += f"\n   {route}"
        lines.append(line)
    return "\n".join(lines)


def _format_hotels(options, data):
    nights = data.get("nights", "?")
    lines = [f"🏨 *Hotels* ({nights} nights):"]
    for i, o in enumerate(options, 1):
        name = o.get("name", "Hotel")
        total = o.get("price_display", "?")
        per_night = o.get("per_night_display", "")
        room = o.get("room_type") or ""
        line = f"{i}) {name} — {total}"
        if per_night:
            line += f" ({per_night}/night)"
        if room:
            line += f"\n   {room}"
        lines.append(line)
    return "\n".join(lines)


def _format_tours(options, data):
    lines = ["🎟️ *Tours:*"]
    for i, o in enumerate(options, 1):
        name = o.get("name", "Tour")
        price = o.get("price_display", "?")
        duration = o.get("duration") or ""
        rating = o.get("rating")
        line = f"{i}) {name} — {price}/adult"
        bits = []
        if duration:
            bits.append(duration)
        if rating:
            bits.append(f"★ {rating}")
        if bits:
            line += f" · {' · '.join(bits)}"
        lines.append(line)
    return "\n".join(lines)


def _format_transfers(options, data):
    lines = ["🚗 *Transfers:*"]
    for i, o in enumerate(options, 1):
        veh = o.get("vehicle_name") or o.get("vehicle_type", "Vehicle")
        price = o.get("price_display", "?")
        cap = o.get("capacity")
        ttype = o.get("transfer_type", "")
        line = f"{i}) {veh} — {price}"
        bits = []
        if ttype:
            bits.append(ttype)
        if cap:
            bits.append(f"{cap} pax")
        if bits:
            line += f" · {' · '.join(bits)}"
        lines.append(line)
    return "\n".join(lines)


def _format_restaurants(options, data):
    lines = ["🍽️ *Restaurants:*"]
    for i, o in enumerate(options, 1):
        name = o.get("name", "Restaurant")
        price = o.get("price_display", "?")
        cuisine = o.get("cuisine") or ""
        rating = o.get("rating")
        line = f"{i}) {name} — {price}/adult"
        bits = []
        if cuisine:
            bits.append(cuisine)
        if rating:
            bits.append(f"★ {rating}")
        if bits:
            line += f" · {' · '.join(bits)}"
        lines.append(line)
    return "\n".join(lines)


def _format_visas(options, data):
    lines = ["🛂 *Visa options:*"]
    pricing_avail = data.get("pricing_available", True)
    for i, o in enumerate(options, 1):
        vtype = o.get("visa_type", "Visa")
        price = o.get("price_display", "?")
        stay = o.get("stay_duration") or ""
        line = f"{i}) {vtype}"
        if pricing_avail and price not in ("₹0", "?"):
            line += f" — {price}/person"
        if stay:
            line += f" · stay {stay}"
        lines.append(line)
    if not pricing_avail:
        lines.append("_(System pricing unavailable; budget ~₹6-8k/person)_")
    return "\n".join(lines)


# ── Chunking ───────────────────────────────────────────────────────────


def _chunk_for_whatsapp(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split into <=limit char chunks at paragraph/line boundaries."""
    text = text.strip()
    if not text:
        return ["(empty response)"]
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    current = ""
    for para in text.split("\n\n"):
        candidate = (current + "\n\n" + para).strip() if current else para
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        if len(para) <= limit:
            current = para
        else:
            for line in para.split("\n"):
                if len(current) + len(line) + 1 <= limit:
                    current = (current + "\n" + line).strip() if current else line
                else:
                    if current:
                        chunks.append(current)
                    current = line[:limit]
    if current:
        chunks.append(current)
    return chunks