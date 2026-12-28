"""The optional saved library requires an authenticated Supabase user."""
import os
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Header, HTTPException

from .config import ServiceError


def library_config():
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    if os.getenv("DATABASE_URL") and url.startswith("https://") and key.startswith("sb_publishable_"):
        return {"url": url, "key": key}
    return None


def account(x_library_token: Annotated[str, Header()] = "") -> str:
    if not x_library_token:
        raise HTTPException(401, "Sign in to access your saved library.")
    config = library_config()
    if not config:
        raise ServiceError("The saved library is not configured.")
    try:
        response = httpx.get(config["url"] + "/auth/v1/user", timeout=8,
                             headers={"apikey": config["key"], "Authorization": "Bearer " + x_library_token})
        if response.status_code in (401, 403):
            raise HTTPException(401, "Sign in again to access your library.")
        response.raise_for_status()
        user = response.json()
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise ServiceError("Could not verify the signed-in account.")
        if user.get("is_anonymous") or user.get("role") != "authenticated":
            raise HTTPException(403, "Sign in with a permanent account.")
        return str(UUID(user["id"]))
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        raise ServiceError("Sign-in verification unavailable. Your temporary session still works.") from exc


def optional_account(x_library_token: Annotated[str, Header()] = "") -> str | None:
    # A failed verification must never turn an authenticated request into a guest request.
    return account(x_library_token) if x_library_token else None
