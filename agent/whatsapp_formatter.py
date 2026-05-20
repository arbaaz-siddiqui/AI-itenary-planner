"""Format agent responses for WhatsApp delivery.

Converts the rich tool output (flight cards, hotel cards) into plain text
WhatsApp can render. Returns a list of message chunks (WhatsApp has a
~1600 char limit per message; we chunk at ~1400 to be safe).
"""
from __future__ import annotations
import json
import logging
from typing import Iterable
from langchain_core.messages import AIMessage, ToolMessage

log = logging.getLogger(__name__)

MAX_CHUNK_CHARS = 1400


def format_response_for_whatsapp(agent_response: dict) -> list[str]:
    """Take a LangGraph agent response and produce WhatsApp-ready message chunks."""
    # 1. The agent's text reply
    text_parts: list[str] = []
    for msg in agent_response.get("messages", []):
        if isinstance(msg, AIMessage):
            content = msg.content
            if isinstance(content, str) and content.strip():
                text_parts.append(content.strip())
            elif isinstance(content, list):
                # Anthropic returns a list of {type, text} blocks
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text":
                        t = block.get("text", "").strip()
                        if t:
                            text_parts.append(t)

    main_text = "\n\n".join(text_parts) if text_parts else "(no response)"

    # 2. Extract structured tool results so we can append a tidy summary
    summaries = _summarize_tool_results(agent_response)

    # 3. Combine and chunk
    pieces: list[str] = [main_text]
    pieces.extend(summaries)
    full = "\n\n".join(p for p in pieces if p)

    return _chunk_for_whatsapp(full)


def _summarize_tool_results(agent_response: dict) -> list[str]:
    """Build short, WhatsApp-friendly summaries of tool result options.

    Only summarize the LAST result for each tool (most recent search wins).
    Skip summaries if the agent's text already mentions the options explicitly.
    """
    last_results_by_tool: dict[str, dict] = {}
    for msg in agent_response.get("messages", []):
        if isinstance(msg, ToolMessage):
            content = msg.content
            if isinstance(content, str):
                try:
                    data = json.loads(content)
                except json.JSONDecodeError:
                    continue
            else:
                data = content
            if isinstance(data, dict) and isinstance(data.get("options"), list):
                tool = getattr(msg, "name", "tool")
                last_results_by_tool[tool] = data

    summaries = []
    for tool, data in last_results_by_tool.items():
        formatted = _format_options_block(tool, data)
        if formatted:
            summaries.append(formatted)
    return summaries


def _format_options_block(tool: str, data: dict) -> str:
    """Render a top-3 list of options for a given tool."""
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


def _format_flights(options: list[dict], data: dict) -> str:
    lines = [f"FLIGHTS (top {len(options)} of {data.get('total_results', '?')}):"]
    for i, o in enumerate(options, 1):
        airline = o.get("airline", "?")
        price = o.get("price_display", "?")
        stops = o.get("stops", 0)
        stops_str = "direct" if stops == 0 else f"{stops} stop" + ("s" if stops > 1 else "")
        dur = o.get("duration_min", 0)
        dur_str = f"{dur // 60}h {dur % 60:02d}m" if dur else ""
        route = o.get("route_outbound") or ""
        line = f"{i}) {airline} - {price} - {stops_str}"
        if dur_str:
            line += f", {dur_str}"
        if route:
            line += f"\n   {route}"
        lines.append(line)
    lines.append('Reply with the number to pick (e.g. "1").')
    return "\n".join(lines)


def _format_hotels(options: list[dict], data: dict) -> str:
    nights = data.get("nights", "?")
    lines = [f"HOTELS ({nights} nights, top {len(options)}):"]
    for i, o in enumerate(options, 1):
        name = o.get("name", "Hotel")
        total = o.get("price_display", "?")
        per_night = o.get("per_night_display", "")
        room = o.get("room_type") or ""
        board = o.get("board") or ""
        line = f"{i}) {name}\n   {total} ({per_night}/night)"
        if room:
            line += f"\n   {room}"
        if board:
            line += f" - {board}"
        lines.append(line)
    lines.append('Reply with the number to pick.')
    return "\n".join(lines)


def _format_tours(options: list[dict], data: dict) -> str:
    lines = [f"TOURS (top {len(options)} of {data.get('total_results', '?')}):"]
    for i, o in enumerate(options, 1):
        name = o.get("name", "Tour")
        price = o.get("price_display", "?")
        duration = o.get("duration") or ""
        rating = o.get("rating")
        line = f"{i}) {name} - {price}/adult"
        bits = []
        if duration:
            bits.append(duration)
        if rating:
            bits.append(f"rating {rating}")
        if bits:
            line += f"\n   {' | '.join(bits)}"
        lines.append(line)
    return "\n".join(lines)


def _format_transfers(options: list[dict], data: dict) -> str:
    lines = [f"TRANSFERS (top {len(options)}):"]
    for i, o in enumerate(options, 1):
        veh = o.get("vehicle_name") or o.get("vehicle_type", "Vehicle")
        price = o.get("price_display", "?")
        cap = o.get("capacity")
        ttype = o.get("transfer_type", "")
        line = f"{i}) {veh} - {price}"
        bits = []
        if ttype:
            bits.append(ttype)
        if cap:
            bits.append(f"{cap} pax")
        if bits:
            line += f"\n   {' | '.join(bits)}"
        lines.append(line)
    lines.append('Reply with the number to pick.')
    return "\n".join(lines)


def _format_restaurants(options: list[dict], data: dict) -> str:
    lines = [f"RESTAURANTS (top {len(options)}):"]
    for i, o in enumerate(options, 1):
        name = o.get("name", "Restaurant")
        price = o.get("price_display", "?")
        cuisine = o.get("cuisine") or ""
        rating = o.get("rating")
        line = f"{i}) {name} - {price}/adult"
        bits = []
        if cuisine:
            bits.append(cuisine)
        if rating:
            bits.append(f"rating {rating}")
        if bits:
            line += f"\n   {' | '.join(bits)}"
        lines.append(line)
    return "\n".join(lines)


def _format_visas(options: list[dict], data: dict) -> str:
    lines = ["VISA OPTIONS:"]
    pricing_avail = data.get("pricing_available", True)
    for i, o in enumerate(options, 1):
        vtype = o.get("visa_type", "Visa")
        price = o.get("price_display", "?")
        stay = o.get("stay_duration") or ""
        processing = o.get("processing_days") or ""
        line = f"{i}) {vtype}"
        if pricing_avail and price != "₹0":
            line += f" - {price}/person"
        bits = []
        if stay:
            bits.append(f"stay {stay}")
        if processing:
            bits.append(f"process {processing}")
        if bits:
            line += f"\n   {' | '.join(bits)}"
        lines.append(line)
    if not pricing_avail:
        lines.append(
            "(Visa pricing not available in system - typically AED 350-500 per person)"
        )
    return "\n".join(lines)


def _chunk_for_whatsapp(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split a long message into <= limit char chunks at paragraph/line boundaries."""
    if len(text) <= limit:
        return [text] if text.strip() else ["(empty response)"]

    chunks: list[str] = []
    current = ""
    for para in text.split("\n\n"):
        candidate = (current + "\n\n" + para).strip() if current else para
        if len(candidate) <= limit:
            current = candidate
            continue
        # Flush what we have
        if current:
            chunks.append(current)
            current = ""
        # If the para itself is too long, hard-split by lines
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