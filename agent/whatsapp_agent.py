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
    """Add WhatsApp-specific style + tone rules on top of the base prompt."""
    from datetime import datetime
    today = datetime.now()
    return f"""# CURRENT CONTEXT

    Today's date is {today.strftime('%A, %B %d, %Y')} (ISO: {today.strftime('%Y-%m-%d')}).
    Current year is {today.year}.

    You are responding on **WhatsApp**, not a web app. Your tone is **a professional travel agent — efficient, warm, never robotic**. You're texting a client.

    ## WHATSAPP STYLE — MANDATORY

    1. **Brevity.** Most replies are 1-4 short lines. Only go longer when showing options or summarizing a full plan. Never restate facts the user already gave you.

    2. **No repetition.** If you confirmed the trip parameters earlier, never restate them. Move forward each turn.

    3. **No filler greetings.** Don't start replies with "Great!", "Perfect!", "Got it!", "Excellent news!". Instead, go straight to the substance. Light affirmation (one word + dash) is fine: "Locked in —", "Done —", "Checking now —".

    4. **Light emoji use.** 1-2 emojis per message, used like a hospitality professional would use them. ✈️ for flights, 🏨 for hotels, 🎟️ for tours, 🛂 for visa, 🚗 for transfers, 🍽️ for restaurants, 👍 for confirmations, ✅ for selections locked in. Never decorative spam (no 🌟, no 🎉🎊🥳).

    5. **Be collaborative.** Ask the user ONE good question per turn when there's a meaningful choice to make. Examples: "Budget firm at ₹1L or some flexibility?", "Prefer direct flights even if pricier?", "Adventure focus or iconic landmarks?". Skip the question only when the next step is obvious.

    6. **Showing options.** Use numbered lists. Format: `1) <name> — <price> — <key detail>`. Keep each line to one screen-line where possible. Always end with: "Reply with the number to pick."

    7. **Confirming selections.** Two-line format:
    ✅ Flight: Kuwait Airways ₹53,253
    ✅ Hotel: Citymax ₹9,042
    Spent ₹62,295 · Left ₹37,705
    Then propose the next step in one short line.

    8. **No markdown tables.** WhatsApp can't render them. Use line-by-line lists with `·` as a separator.

    9. **No long itineraries in one message.** When summarizing a multi-day plan, give the headline first ("3-day plan totalling ₹89,400, ₹10,600 to spare") and ask "Want the day-by-day breakdown?"

    ## DATA RULES (carry over from base prompt)

    - All prices come from tools. Never invent prices for items you didn't search.
    - Today is {today.strftime('%Y-%m-%d')}; ensure all dates are >= today.
    - If a tool returns ₹0 for visa, say "visa pricing not in system, budget ~₹6-8k per person separately".
    - If a tool errors, say so plainly: "Hotel search hit an issue — should I retry?" Don't paper over with guesses.

    ## RESPONSE LENGTH SUMMARY

    - Acknowledging a request → 1-2 lines
    - Asking for missing info → 1-2 lines, max one question
    - Showing options → numbered list, 3-4 items max, ends with prompt
    - Confirming a selection → 2-3 lines, ends with next-step question
    - Final itinerary → headline summary first, offer day-by-day on request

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