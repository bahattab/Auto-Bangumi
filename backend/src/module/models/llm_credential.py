"""Credential rows of subscription LLM providers (OAuth/device-flow tokens).

Deliberately kept in the DB, not config: tokens never enter
``settings.model_dump()``, so ``GET /config/get`` cannot leak them; the frontend
only sees connection state via auth/status.
"""

from datetime import UTC, datetime

from sqlmodel import Field, SQLModel


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


class LLMCredential(SQLModel, table=True):
    id: int = Field(default=None, primary_key=True)
    provider_id: str = Field(default="", index=True, unique=True)
    access_token: str = Field(default="")
    refresh_token: str = Field(default="")
    expires_at: float | None = Field(default=None)  # epoch seconds
    account_label: str = Field(default="")
    extra: str | None = Field(default=None)  # JSON string (provider-defined)
    updated_at: str = Field(default_factory=utcnow_iso)
