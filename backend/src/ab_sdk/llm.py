"""LLM provider adapter contract.

A third-party LLM plugin returns an :class:`LLMProviderAdapter` subclass with
``@provider(points.LLM_PROVIDER, id=...)`` (the provider id must equal ``info.id``);
users select that id in the LLM settings.

One provider = one `LLMProviderAdapter` subclass: client construction,
`parse`/`list_models`, and (for subscription providers) auth flow hooks. The three
builtins and the Chinese presets use api_key; subscription plugins (device_code/oauth)
implement the auth hooks separately.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar, Literal, Optional

import httpx2
from pydantic import BaseModel


class ProviderInfo(BaseModel):
    """Static provider description driving the frontend form and registry listing."""

    id: str
    display_name: str
    auth_kind: Literal["api_key", "oauth", "device_code"] = "api_key"
    builtin: bool = False
    needs_base_url: bool = False
    preset_base_url: str = ""
    default_model: str = ""
    # Whether the OpenAI-compatible endpoint supports json_schema structured output;
    # if False, fall back to json_object + schema in the prompt (DeepSeek/MiniMax).
    supports_json_schema: bool = True
    plugin_version: str | None = None


class AuthChallenge(BaseModel):
    """Result of begin_auth: all the user needs to complete authorization."""

    method: Literal["redirect_paste", "device_code"]
    authorize_url: str | None = None
    user_code: str | None = None
    verification_uri: str | None = None
    expires_in: int = 600
    state: str


class TokenSet(BaseModel):
    """Credentials from one successful auth (persisted server-side, never sent out)."""

    access_token: str
    refresh_token: str = ""
    expires_at: float | None = None  # epoch seconds
    account_label: str = ""
    extra: dict = {}


class AuthExpiredError(Exception):
    """Credentials expired and refresh failed: the caller should trip immediately and
    tell the user to reconnect."""


@dataclass
class AdapterContext:
    """All dependencies an adapter can reach (it reads no global config otherwise)."""

    model: str
    api_key: str = ""
    base_url: str = ""
    timeout: float = 20.0
    # llm._build_http_client: the proxy-aware httpx2 client factory (injected so its
    # patch path stays in llm.py).
    build_http_client: Callable[[float], httpx2.AsyncClient] | None = None
    # CredentialStore from M3; always None for api_key adapters.
    credentials: Any = None


class LLMProviderAdapter(ABC):
    """Base class of provider adapters."""

    info: ClassVar[ProviderInfo]

    _http_client: httpx2.AsyncClient | None = None

    def __init__(self, ctx: AdapterContext) -> None:
        self.ctx = ctx
        # An empty model falls back to this provider's default (presets/plugins have
        # their own, so openai's default is never used by mistake).
        self.model = ctx.model or self.info.default_model

    @abstractmethod
    async def parse(self, raw: str) -> dict | None:
        """Parse a torrent title into an Episode-shaped dict; None on failure."""

    @abstractmethod
    async def list_models(self) -> list[str]:
        """List available model ids (ascending)."""

    async def aclose(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()

    # ------------------------------------------------------------ auth hooks
    # Overridden only by oauth / device_code adapters; api_key ones do not support it.

    async def begin_auth(self) -> AuthChallenge:
        raise NotImplementedError(f"{self.info.id} does not support interactive auth")

    async def complete_auth(self, state: str, user_input: str = "") -> TokenSet:
        raise NotImplementedError(f"{self.info.id} does not support interactive auth")

    async def refresh(self, tokens: TokenSet) -> TokenSet:
        raise NotImplementedError(f"{self.info.id} does not support token refresh")

    async def revoke(self, tokens: TokenSet) -> None:  # noqa: B027 optional hook
        """Revoke remote credentials, best effort; no-op by default."""
