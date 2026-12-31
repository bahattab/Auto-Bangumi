"""Helpers for plugin configuration models."""

from typing import Any

from pydantic import Field


def secret_field(default: str = "", *, description: str = "", **kwargs: Any) -> Any:
    """Declare a secret field (password, token, cookie, etc.).

    The WebUI renders it as a password input; config read APIs return only a mask, and
    saving a mask keeps the original value.
    Usage: ``cookie: str = secret_field(description="Site cookie")``.
    """
    return Field(
        default, description=description, json_schema_extra={"secret": True}, **kwargs
    )
