"""FastAPI service that bridges Twilio WhatsApp to the LangGraph agent.

Run locally:
    uvicorn whatsapp_service:app --reload --port 8000

On Render/Railway/Fly:
    uvicorn whatsapp_service:app --host 0.0.0.0 --port $PORT

Twilio webhook URL:
    https://<your-host>/whatsapp
"""
from __future__ import annotations
import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Form, Request, Response, HTTPException
from twilio.rest import Client as TwilioClient

import config
from agent.whatsapp_agent import (
    get_whatsapp_agent,
    invoke_for_phone,
    reset_thread_for_phone,
)
from agent.whatsapp_formatter import format_response_for_whatsapp

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("whatsapp_service")

# ── Twilio config ───────────────────────────────────────────────
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
TWILIO_WHATSAPP_FROM = os.getenv(
    "TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886"
).strip()  # sandbox default

_twilio_client: Optional[TwilioClient] = None


def get_twilio() -> TwilioClient:
    global _twilio_client
    if _twilio_client is None:
        if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN:
            raise RuntimeError(
                "Missing TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN env vars"
            )
        _twilio_client = TwilioClient(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    return _twilio_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Warm up the agent at startup so the first message isn't slow."""
    log.info("Booting WhatsApp service...")

    # Validate config
    issues = []
    if not config.ANTHROPIC_API_KEY:
        issues.append("ANTHROPIC_API_KEY missing")
    if not config.ACTIVITYLINKER_TOKEN:
        issues.append("ACTIVITYLINKER_TOKEN missing")
    if not TWILIO_ACCOUNT_SID:
        issues.append("TWILIO_ACCOUNT_SID missing")
    if not TWILIO_AUTH_TOKEN:
        issues.append("TWILIO_AUTH_TOKEN missing")
    if issues:
        log.error("Config issues: %s", "; ".join(issues))

    # Warm up agent
    try:
        get_whatsapp_agent()
        log.info("Agent ready.")
    except Exception as e:
        log.exception("Failed to build agent at startup: %s", e)

    yield
    log.info("Shutting down.")


app = FastAPI(lifespan=lifespan)


# ── Background worker ────────────────────────────────────────────
def process_and_reply(from_number: str, body: str):
    """Run the agent and push the reply back via Twilio REST.

    This runs in a background thread so the webhook can return 200 immediately.
    """
    try:
        log.info("Processing message from %s: %s", from_number, body[:80])

        # Run the agent (blocking, can take 10-30s)
        response = invoke_for_phone(from_number, body)

        # Format response for WhatsApp (chat text + structured search results)
        chunks = format_response_for_whatsapp(response)

        # Send each chunk as a separate WhatsApp message
        twilio = get_twilio()
        for chunk in chunks:
            twilio.messages.create(
                from_=TWILIO_WHATSAPP_FROM,
                to=from_number,
                body=chunk,
            )
            log.info("Sent reply chunk (%d chars) to %s", len(chunk), from_number)

    except Exception as e:
        log.exception("Error processing message from %s", from_number)
        # Try to notify user
        try:
            get_twilio().messages.create(
                from_=TWILIO_WHATSAPP_FROM,
                to=from_number,
                body=(
                    "Sorry, I hit a technical issue while planning your trip. "
                    "Please try again in a minute. If it keeps happening, "
                    "send 'reset' to start over."
                ),
            )
        except Exception:
            log.exception("Couldn't even send error message.")


# ── Webhook ──────────────────────────────────────────────────────
@app.post("/whatsapp")
async def whatsapp_webhook(
    request: Request,
    From: str = Form(...),
    Body: str = Form(""),
    NumMedia: int = Form(0),
):
    """Twilio calls this when a WhatsApp message arrives."""
    log.info("Incoming WhatsApp from %s: %r", From, Body[:100])

    body = (Body or "").strip()

    # Quick commands handled inline (synchronous response)
    if body.lower() in {"reset", "restart", "new", "new trip", "/reset"}:
        reset_thread_for_phone(From)
        return _twiml_reply(
            "Trip reset. Tell me where you'd like to go, your dates, and your budget."
        )

    if body.lower() in {"help", "/help", "?"}:
        return _twiml_reply(
            "I'm a Dubai trip planner. Tell me:\n"
            "- Where you're flying from (Indian city)\n"
            "- Travel dates\n"
            "- Number of travelers\n"
            "- Budget in INR\n\n"
            "Example: \"Delhi to Dubai, Aug 1-4, 2 adults, 1L budget\"\n\n"
            "Commands: 'reset' to start over, 'help' for this message."
        )

    if not body:
        return _twiml_reply("Send me a message describing your trip plan.")

    # For real planning requests: ACK immediately, process in background
    threading.Thread(
        target=process_and_reply,
        args=(From, body),
        daemon=True,
    ).start()

    # Don't send anything in the immediate TwiML response - background thread will send.
    # An empty TwiML response tells Twilio we got the message but won't reply synchronously.
    return Response(
        content='<?xml version="1.0" encoding="UTF-8"?><Response></Response>',
        media_type="application/xml",
    )


@app.get("/")
async def root():
    """Health check."""
    return {"status": "ok", "service": "whatsapp_itinerary_agent"}


@app.get("/health")
async def health():
    return {"status": "ok"}


# ── Helpers ──────────────────────────────────────────────────────
def _twiml_reply(text: str) -> Response:
    """Return a TwiML response that replies synchronously with `text`."""
    # Escape XML special chars in text
    safe = (
        text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
    )
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<Response><Message>{safe}</Message></Response>'
    )
    return Response(content=xml, media_type="application/xml")