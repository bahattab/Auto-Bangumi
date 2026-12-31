"""MCP tools and resources provided by plugins (points.MCP_TOOL /
points.MCP_RESOURCE).

Every list / call reads the extension registry afresh, so plugin load, reload and
disable take effect immediately. External names are prefixed with the plugin id to
avoid collisions with built-ins and other plugins:

- Tool name ``<plugin-id>__<id>``: many MCP clients pass tool names straight to the
  LLM API, and Anthropic / OpenAI tool names only allow ``^[a-zA-Z0-9_-]{1,64}$``,
  so ``.`` is not used. Plugin ids contain only lowercase letters, digits and
  hyphens, so the first ``__`` is the separator, unambiguously.
- Resource URI ``autobangumi://plugins/<plugin-id>/<id>``.

A failing or timed-out plugin handler counts toward that plugin's circuit breaker.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any

import jsonschema
from mcp import types
from pydantic import AnyUrl

from ab_sdk import points
from ab_sdk.mcp import DEFAULT_TOOL_TIMEOUT, McpResource, McpTool
from module.plugin.host import get_registry
from module.plugin.registry import ProviderEntry

from .runtime import get_context

logger = logging.getLogger(__name__)

TOOL_SEPARATOR = "__"
RESOURCE_PREFIX = "autobangumi://plugins/"
_TOOL_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _record(plugin_id: str, reason: str | None) -> None:
    """Count the call result toward the plugin's circuit breaker (skipped when the
    MCP runtime has no AppContext bound)."""
    ctx = get_context()
    if ctx is None:
        return
    breaker = ctx.plugins.breaker
    if reason is None:
        breaker.record_success(plugin_id)
    else:
        breaker.record_failure(plugin_id, reason)


def _resolve(
    point: str, expected: type, spec: Callable[[ProviderEntry, Any], Any]
) -> list[tuple[ProviderEntry, Any, Any]]:
    """Call all plugin factories of the extension point and build the external MCP
    description with ``spec``, skipping entries that fail, have the wrong type or
    have invalid fields (MCP model validation failure)."""
    resolved = []
    for entry in get_registry().providers(point).values():
        try:
            impl = entry.factory()
            if not isinstance(impl, expected):
                raise TypeError(f"expected {expected.__name__}, got {type(impl)}")
            described = spec(entry, impl)
        except Exception as e:
            reason = f"{point} {entry.id}: {type(e).__name__}: {e}"
            logger.warning("[Plugin:%s] %s", entry.plugin_id, reason)
            _record(entry.plugin_id, reason)
            continue
        resolved.append((entry, impl, described))
    return resolved


# ------------------------------------------------------------------ tools


def tool_name(plugin_id: str, tool_id: str) -> str:
    return f"{plugin_id}{TOOL_SEPARATOR}{tool_id}"


def _tool_spec(entry: ProviderEntry, tool: McpTool) -> types.Tool:
    return types.Tool(
        name=tool_name(entry.plugin_id, entry.id),
        description=tool.description,
        input_schema=tool.input_schema,
    )


def _plugin_tools() -> dict[str, tuple[ProviderEntry, McpTool, types.Tool]]:
    tools = {}
    for entry, tool, spec in _resolve(points.MCP_TOOL, McpTool, _tool_spec):
        name = spec.name
        if not _TOOL_NAME.match(name):
            logger.warning(
                "[Plugin:%s] Invalid MCP tool name %r (only letters, digits, _ and "
                "-, at most 64 characters), skipped",
                entry.plugin_id,
                name,
            )
            continue
        tools[name] = (entry, tool, spec)
    return tools


def list_plugin_tools() -> list[types.Tool]:
    return [spec for _, (_, _, spec) in sorted(_plugin_tools().items())]


async def call_plugin_tool(name: str, arguments: dict) -> tuple[bool, Any]:
    """Call a plugin tool; return ``(False, None)`` if ``name`` is not a plugin tool.

    Exceptions from plugin handlers propagate (``AutoBangumiMCP.call_tool`` turns
    them into error results), after being counted by the circuit breaker.
    """
    if TOOL_SEPARATOR not in name:
        return False, None
    found = _plugin_tools().get(name)
    if found is None:
        return False, None
    entry, tool, _ = found
    # The mcp 2 server no longer validates arguments against inputSchema; invalid
    # arguments are the client's fault and do not count toward the circuit breaker
    try:
        jsonschema.validate(arguments, tool.input_schema)
    except jsonschema.ValidationError as e:
        raise ValueError(f"Input validation error: {e.message}") from None
    except jsonschema.SchemaError as e:
        # An invalid input_schema itself is the plugin's fault: count it
        _record(
            entry.plugin_id,
            f"MCP tool {entry.id}: invalid input_schema: {e.message}",
        )
        raise
    try:
        result = await asyncio.wait_for(tool.handler(arguments), tool.timeout)
    except Exception as e:
        reason = (
            f"MCP tool {entry.id} timed out ({tool.timeout}s)"
            if isinstance(e, TimeoutError)
            else f"MCP tool {entry.id}: {type(e).__name__}: {e}"
        )
        _record(entry.plugin_id, reason)
        raise
    _record(entry.plugin_id, None)
    return True, result


# ------------------------------------------------------------------ resources


def resource_uri(plugin_id: str, resource_id: str) -> str:
    return f"{RESOURCE_PREFIX}{plugin_id}/{resource_id}"


def _resource_spec(entry: ProviderEntry, resource: McpResource) -> types.Resource:
    return types.Resource(
        uri=str(AnyUrl(resource_uri(entry.plugin_id, entry.id))),
        name=resource.name,
        description=resource.description or None,
        mime_type=resource.mime_type,
    )


def _plugin_resources() -> dict[str, tuple[ProviderEntry, McpResource, types.Resource]]:
    # Keyed by the URI as normalized by AnyUrl: ids with spaces or non-ASCII
    # characters get percent-encoded, and clients send back exactly the encoded form
    # from the list when reading
    return {
        spec.uri: (entry, resource, spec)
        for entry, resource, spec in _resolve(
            points.MCP_RESOURCE, McpResource, _resource_spec
        )
    }


def list_plugin_resources() -> list[types.Resource]:
    return [spec for _, (_, _, spec) in sorted(_plugin_resources().items())]


async def read_plugin_resource(uri: str) -> tuple[bool, Any]:
    """Read a plugin resource; return ``(False, None)`` if ``uri`` is not a plugin
    resource."""
    if not uri.startswith(RESOURCE_PREFIX):
        return False, None
    found = _plugin_resources().get(uri)
    if found is None:
        return False, None
    entry, resource, _ = found
    # McpResource has no timeout field; use the tools' default timeout
    try:
        result = await asyncio.wait_for(resource.handler(), DEFAULT_TOOL_TIMEOUT)
    except Exception as e:
        reason = (
            f"MCP resource {entry.id} timed out ({DEFAULT_TOOL_TIMEOUT}s)"
            if isinstance(e, TimeoutError)
            else f"MCP resource {entry.id}: {type(e).__name__}: {e}"
        )
        _record(entry.plugin_id, reason)
        raise
    _record(entry.plugin_id, None)
    return True, result
