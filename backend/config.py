import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 150
MAX_CHARS = 400_000
MAX_DOCUMENTS = 5
DIMENSIONS = 1024


def ai_enabled() -> bool:
    return os.getenv("ENABLE_WORKERS_AI", "").lower() == "true" and all(
        os.getenv(key) for key in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
    )


class DocumentError(ValueError):
    """A safe, user-facing validation error."""


class ServiceError(RuntimeError):
    """A service failed or is disabled."""
