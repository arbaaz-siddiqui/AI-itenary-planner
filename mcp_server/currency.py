"""Currency conversion helpers (POC-grade; use a real FX API in production)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import config


def to_inr(amount: float, source_currency: str) -> float:
    """Convert any supported currency to INR."""
    if amount is None:
        return 0.0
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return 0.0

    # API sometimes returns "AED " with trailing space
    cur = (source_currency or "INR").strip().upper()

    if cur in ("INR", "RUPEE", "RS", "₹"):
        return amount
    if cur == "AED":
        return amount * config.AED_TO_INR
    if cur == "USD":
        return amount * config.USD_TO_INR
    if cur == "EUR":
        return amount * config.EUR_TO_INR
    if cur == "GBP":
        return amount * config.GBP_TO_INR
    if cur == "SGD":
        return amount * config.SGD_TO_INR
    # Unknown currency: best-effort, treat as INR but log
    import logging
    logging.getLogger(__name__).warning(
        "Unknown currency '%s', treating as INR (amount=%s)", cur, amount
    )
    return amount


def format_inr(amount: float) -> str:
    """Format as ₹X,XXX (Indian thousands grouping)."""
    if amount is None:
        return "₹0"
    n = int(round(amount))
    if n < 0:
        return f"-{format_inr(-n)}"
    s = str(n)
    if len(s) <= 3:
        return f"₹{s}"
    last3, rest = s[-3:], s[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return f"₹{','.join(groups)},{last3}"