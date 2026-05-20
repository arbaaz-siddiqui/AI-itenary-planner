"""Phone-number → LangGraph thread mapping with SQLite persistence.

Twilio messages don't carry session state. We use the WhatsApp number as
the thread ID so each user has their own continuous conversation.
"""
from __future__ import annotations
import logging
import os
import sqlite3
import uuid
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.sqlite import SqliteSaver

import config
from agent.prompts import SYSTEM_PROMPT
from agent.tools import ALL_TOOLS

log = logging.getLogger(__name__)


# SQLite file lives next to the project. On Render the disk is ephemeral
# unless you mount a persistent disk — see deployment notes.
_DB_PATH = os.getenv("WHATSAPP_DB_PATH", "whatsapp_state.db")

_agent_instance = None
_db_conn = None


def _get_db():
    """Open (and remember) the SQLite connection for the checkpointer."""
    global _db_conn
    if _db_conn is None:
        _db_conn = sqlite3.connect(
            _DB_PATH,
            check_same_thread=False,  # FastAPI uses multiple threads
            isolation_level=None,
        )
    return _db_conn


def _build_dynamic_prompt() -> str:
    """Same as agent/graph.py but adds WhatsApp-specific formatting rules."""
    from datetime import datetime
    today = datetime.now()
    return f"""# CURRENT CONTEXT (read this first)

Today's date is {today.strftime('%A, %B %d, %Y')} (ISO: {today.strftime('%Y-%m-%d')}).
The current year is {today.year}.

You are talking to the user over **WhatsApp**, not a web app. This means:

- NO markdown tables (WhatsApp renders them as garbage text).
- NO long bullet lists with many bullets. Keep responses tight.
- Maximum response length: 6-8 short lines per message. The system will chunk longer responses, but aim short.
- Use plain numbered lists (1. ... 2. ...) instead of bullet points where possible.
- DO NOT use emojis.
- When showing options (flights, hotels, tours), present 3 max as numbered items: "1) Emirates ₹70,041 - direct, 4h 30m". The user replies with the number they want.
- Confirm selections explicitly: "Got it - Emirates flight at ₹70,041. Remaining budget: ₹29,959. Want to look at hotels next?"
- For long itineraries, send the overview first and offer "want the day-by-day plan?" as a follow-up rather than dumping everything.

When the user mentions a month or date without a year, assume the upcoming
occurrence relative to today. Always pass tool dates in YYYY-MM-DD format
and verify they are >= today.

---

""" + SYSTEM_PROMPT


def get_whatsapp_agent():
    """Build (and cache) the WhatsApp agent with SQLite persistence."""
    global _agent_instance
    if _agent_instance is not None:
        return _agent_instance

    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY missing")

    llm = ChatAnthropic(
        model=config.ANTHROPIC_MODEL,
        anthropic_api_key=config.ANTHROPIC_API_KEY,
        temperature=0.2,
        max_tokens=4096,
    )

    conn = _get_db()
    checkpointer = SqliteSaver(conn)

    _agent_instance = create_react_agent(
        model=llm,
        tools=ALL_TOOLS,
        prompt=SystemMessage(content=_build_dynamic_prompt()),
        checkpointer=checkpointer,
    )

    log.info("WhatsApp agent built (DB: %s)", _DB_PATH)
    return _agent_instance


def _thread_id_for_phone(phone: str) -> str:
    """Use the phone number as the thread ID. Sanitize for safety."""
    return "wa_" + phone.replace("whatsapp:", "").replace("+", "").replace(" ", "")


def invoke_for_phone(phone: str, message: str):
    """Run one turn of the agent for a given phone number."""
    agent = get_whatsapp_agent()
    thread_id = _thread_id_for_phone(phone)
    return agent.invoke(
        {"messages": [HumanMessage(content=message)]},
        config={"configurable": {"thread_id": thread_id}},
    )


def reset_thread_for_phone(phone: str):
    """Clear conversation state for a phone number.

    Easiest way: rename the thread. LangGraph's SqliteSaver doesn't expose
    a clean 'delete thread' API, so we just bump to a new thread ID.
    """
    # Generate a new sub-thread by appending a UUID suffix. The user effectively
    # starts fresh because the new thread has no history.
    old_id = _thread_id_for_phone(phone)
    # Store the suffix in a side-table keyed on phone -> current_suffix
    conn = _get_db()
    conn.execute(
        "CREATE TABLE IF NOT EXISTS thread_resets ("
        "phone TEXT PRIMARY KEY, suffix TEXT)"
    )
    new_suffix = uuid.uuid4().hex[:8]
    conn.execute(
        "INSERT OR REPLACE INTO thread_resets(phone, suffix) VALUES (?, ?)",
        (phone, new_suffix),
    )
    log.info("Reset thread for %s (old=%s, new suffix=%s)", phone, old_id, new_suffix)


# Re-route _thread_id_for_phone to consult the reset suffix table
def _thread_id_for_phone(phone: str) -> str:  # noqa: F811 (intentional override)
    base = "wa_" + phone.replace("whatsapp:", "").replace("+", "").replace(" ", "")
    try:
        conn = _get_db()
        cur = conn.execute(
            "SELECT suffix FROM thread_resets WHERE phone = ?", (phone,)
        )
        row = cur.fetchone()
        if row and row[0]:
            return f"{base}_{row[0]}"
    except sqlite3.OperationalError:
        # Table doesn't exist yet — first run
        pass
    return base