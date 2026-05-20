"""Central configuration. Reads from environment variables with sensible defaults."""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent
load_dotenv(PROJECT_ROOT / ".env")

# ── ActivityLinker API ────────────────────────────────────────────
ACTIVITYLINKER_BASE_URL = os.getenv(
    "ACTIVITYLINKER_BASE_URL",
    "https://apiv2.activitylinker.com"
)
ACTIVITYLINKER_TOKEN = os.getenv("ACTIVITYLINKER_TOKEN", "").strip()
ACTIVITYLINKER_TENANT_ID = os.getenv(
    "ACTIVITYLINKER_TENANT_ID",
    "E1047144-1A17-A2D5-E474-3A1DFEF15B7F"
)

# ── Anthropic ─────────────────────────────────────────────────────
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")

# ── Currency conversion (approximate, for POC) ───────────────────
AED_TO_INR = float(os.getenv("AED_TO_INR", "23.0"))
USD_TO_INR = float(os.getenv("USD_TO_INR", "84.0"))
EUR_TO_INR = float(os.getenv("EUR_TO_INR", "91.0"))
GBP_TO_INR = float(os.getenv("GBP_TO_INR", "106.0"))
SGD_TO_INR = float(os.getenv("SGD_TO_INR", "62.0"))

# ── Timeouts ──────────────────────────────────────────────────────
HTTP_TIMEOUT_SECS = int(os.getenv("HTTP_TIMEOUT_SECS", "60"))


def validate_config() -> list[str]:
    issues = []
    if not ACTIVITYLINKER_TOKEN:
        issues.append("ACTIVITYLINKER_TOKEN is not set in .env")
    if not ANTHROPIC_API_KEY:
        issues.append("ANTHROPIC_API_KEY is not set in .env")
    return issues