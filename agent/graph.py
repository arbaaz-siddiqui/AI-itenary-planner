"""LangGraph agent builder for the itinerary planner."""
from __future__ import annotations
import logging
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.memory import MemorySaver

import config
from agent.prompts import SYSTEM_PROMPT
from agent.tools import ALL_TOOLS

log = logging.getLogger(__name__)


def build_agent(model_name: str = None, temperature: float = 0.2):
    """Construct the LangGraph ReAct agent with Claude + our tools.

    Returns: a compiled LangGraph runnable.
    """
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError(
            "ANTHROPIC_API_KEY missing. Add it to .env (see .env.example)."
        )

    llm = ChatAnthropic(
        model=model_name or config.ANTHROPIC_MODEL,
        anthropic_api_key=config.ANTHROPIC_API_KEY,
        temperature=temperature,
        max_tokens=4096,
    )

    checkpointer = MemorySaver()

    today = date.today().isoformat()
    prompt_with_date = f"TODAY'S DATE: {today}\n\n{SYSTEM_PROMPT}"

    agent = create_react_agent(
        model=llm,
        tools=ALL_TOOLS,
        prompt=SystemMessage(content=prompt_with_date),
        checkpointer=checkpointer,
    )

    log.info("Agent built: model=%s, tools=%d", model_name or config.ANTHROPIC_MODEL, len(ALL_TOOLS))
    return agent


# ── Helpers used by Streamlit ───────────────────────────────────
def extract_assistant_text(response) -> str:
    """Pull the assistant's text reply out of the agent response."""
    messages = response.get("messages", [])
    for msg in reversed(messages):
        # AIMessage with content
        if hasattr(msg, "type") and msg.type == "ai":
            content = msg.content
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                # Anthropic returns list of {type, text} blocks
                texts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
                return "\n".join(t for t in texts if t)
    return "(no response)"


def extract_tool_calls(response) -> list[dict]:
    """Pull all tool calls + their results from the response for the sidebar."""
    out = []
    messages = response.get("messages", [])
    # Build a name lookup from tool_call_id -> tool name
    name_lookup = {}
    for msg in messages:
        if hasattr(msg, "tool_calls") and getattr(msg, "tool_calls", None):
            for tc in msg.tool_calls:
                name_lookup[tc.get("id")] = tc.get("name")

    for msg in messages:
        msg_type = getattr(msg, "type", None)
        if msg_type == "ai" and hasattr(msg, "tool_calls") and getattr(msg, "tool_calls", None):
            for tc in msg.tool_calls:
                out.append({
                    "type": "call",
                    "id": tc.get("id"),
                    "tool": tc.get("name"),
                    "args": tc.get("args", {}),
                })
        elif msg_type == "tool":
            out.append({
                "type": "result",
                "id": getattr(msg, "tool_call_id", None),
                "tool": getattr(msg, "name", None) or name_lookup.get(getattr(msg, "tool_call_id", None)),
                "content": str(getattr(msg, "content", ""))[:500],
            })
    return out


def extract_search_options(response) -> list[dict]:
    """Find structured 'options' lists in any tool results, for card rendering."""
    import json as _json
    cards = []
    messages = response.get("messages", [])
    name_lookup = {}
    for msg in messages:
        if hasattr(msg, "tool_calls") and getattr(msg, "tool_calls", None):
            for tc in msg.tool_calls:
                name_lookup[tc.get("id")] = tc.get("name")

    for msg in messages:
        if getattr(msg, "type", None) == "tool":
            content = getattr(msg, "content", "")
            tool_name = getattr(msg, "name", None) or name_lookup.get(getattr(msg, "tool_call_id", None))
            try:
                data = _json.loads(content) if isinstance(content, str) else content
            except Exception:
                continue
            if isinstance(data, dict) and "options" in data and isinstance(data["options"], list):
                cards.append({"tool": tool_name, "data": data})
    return cards
