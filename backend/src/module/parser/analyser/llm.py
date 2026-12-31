"""Multi-provider LLM title parser (facade).

Provider logic lives in the ``providers/`` package (built-in openai/anthropic/gemini
adapters +
registry); this module keeps three things to preserve existing patch/import paths:

- ``_build_http_client``: proxy-aware httpx2 client factory (tests patch
  ``module.parser.analyser.llm.httpx2``);
- re-exports of shared contracts ``Episode``/``EPISODE_JSON_SCHEMA``/
  ``DEFAULT_PROMPT`` etc. (physically defined in providers/schema.py);
- ``LLMParser``: thin facade with unchanged constructor signature, delegating
  internal client attributes like ``_openai_client`` both ways to the adapter (tests
  rewrite/rebind them directly).
"""

import logging
from typing import Any

import httpx2

from module.network.request_url import proxy_url

from .providers.base import AdapterContext
from .providers.credentials import CredentialStore
from .providers.registry import registry
from .providers.schema import (
    DEFAULT_PROMPT,
    EPISODE_JSON_SCHEMA,
    GEMINI_JSON_INSTRUCTION,
    Episode,
)

logger = logging.getLogger(__name__)

# Tests access/rebind the underlying SDK clients by these names; the facade
# forwards their reads and writes to the adapter instance.
_ADAPTER_ATTRS = frozenset(
    {"_openai_client", "_anthropic_client", "_gemini_client", "_http_client"}
)


class LLMParser:
    """LLM title parser dispatching by provider (adapter facade)."""

    def __init__(
        self,
        api_key: str,
        provider: str = "openai",
        model: str = "gpt-6.1-terra",
        base_url: str = "",
        timeout: float = 20.0,
    ) -> None:
        """Initialize the parser and build the provider's adapter.

        Args:
            api_key: provider API key (required for api_key providers).
            provider: provider id in the registry.
            model: model name.
            base_url: custom endpoint; empty means the official API.
            timeout: timeout in seconds of one LLM request.

        Raises:
            ValueError: api_key empty (api_key providers) or unsupported provider.
        """
        adapter_cls = registry.resolve(provider)
        if adapter_cls.info.auth_kind == "api_key" and not api_key:
            raise ValueError("API key is required.")
        self.provider = provider
        self.model = model
        self._adapter = adapter_cls(
            AdapterContext(
                model=model,
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
                build_http_client=_build_http_client,
                # Subscription adapters read credentials in parse/list_models; api_key
                # ones ignore.
                credentials=CredentialStore(provider),
            )
        )

    def __getattr__(self, name: str) -> Any:
        # Triggered only when normal lookup fails: expose the adapter's client
        # attributes.
        return getattr(object.__getattribute__(self, "_adapter"), name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _ADAPTER_ATTRS:
            setattr(self._adapter, name, value)
        else:
            object.__setattr__(self, name, value)

    async def aclose(self) -> None:
        await self._adapter.aclose()

    async def list_models(self) -> list[str]:
        """List model ids available from the current provider (ascending). SDK errors
        propagate as-is."""
        return await self._adapter.list_models()

    async def parse(self, raw: str, asdict: bool = True) -> dict | None:
        """Parse a torrent title into an Episode-shaped dict; None on failure.

        Args:
            raw: the raw title to parse.
            asdict: kept for compatibility; the result is always a dict (or None).
        """
        result = await self._adapter.parse(raw)
        logger.debug("LLM(%s) parsed result: %s", self.provider, result)
        return result


def _build_http_client(timeout: float) -> httpx2.AsyncClient:
    http_timeout = httpx2.Timeout(
        connect=min(timeout, 10.0),
        read=timeout,
        write=min(timeout, 10.0),
        pool=min(timeout, 10.0),
    )
    return httpx2.AsyncClient(
        proxy=proxy_url(), timeout=http_timeout, follow_redirects=True
    )
