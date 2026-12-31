"""MCP tool and resource contract.

Plugins return a :class:`McpTool` with ``@provider(points.MCP_TOOL, id="search")`` and
a :class:`McpResource` with ``@provider(points.MCP_RESOURCE, id="stats")``. ``id`` only
needs to be unique within the plugin; the host prefixes the plugin id to avoid clashes:

- tool name: ``<plugin-id>__<id>`` (double underscore rather than ``.``, because the
  LLM APIs behind many MCP clients only accept ``^[a-zA-Z0-9_-]{1,64}$`` tool names)
- resource URI: ``autobangumi://plugins/<plugin-id>/<id>``

The MCP endpoint (``/mcp``) uses the host's access control (IP allowlist /
``scope=mcp`` token); plugins need no auth of their own.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TOOL_TIMEOUT = 60.0


@dataclass(frozen=True)
class McpTool:
    """An MCP tool.

    ``handler`` takes the client's argument dict (validated against ``input_schema``)
    and returns a JSON-serializable result, which the host serializes into text
    content. Exceptions return ``{"error": "..."}`` and count towards the breaker.
    """

    description: str
    handler: Callable[[dict[str, Any]], Awaitable[Any]]
    # JSON Schema; no arguments by default
    input_schema: dict[str, Any] = field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )
    # Execution timeout (seconds)
    timeout: float = DEFAULT_TOOL_TIMEOUT


@dataclass(frozen=True)
class McpResource:
    """A read-only MCP resource.

    ``handler`` takes no arguments and returns a string (as is) or a JSON-serializable
    object (serialized to JSON by the host).
    """

    name: str
    handler: Callable[[], Awaitable[Any]]
    description: str = ""
    mime_type: str = "application/json"
