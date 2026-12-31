"""MCP server assembly for AutoBangumi.

``mcp`` is the singleton :class:`AutoBangumiMCP` (an ``MCPServer`` subclass):
built-in tools and resources are registered in ``tools.py`` / ``resources.py`` with
``@mcp.tool()`` / ``@mcp.resource()``; plugin-provided ones are appended and
dispatched in this class's list / call / read.

``create_mcp_starlette_app`` returns a Starlette app for the Streamable HTTP
transport, mounted by ``main.py`` at the ``/mcp`` route.
"""

import json
import logging
from collections.abc import Iterable
from typing import Any

from mcp import types
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ResourceError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyUrl
from starlette.applications import Starlette

from .plugins import (
    call_plugin_tool,
    list_plugin_resources,
    list_plugin_tools,
    read_plugin_resource,
)
from .runtime import set_context

logger = logging.getLogger(__name__)


def _text(value: Any) -> types.TextContent:
    return types.TextContent(
        type="text", text=json.dumps(value, ensure_ascii=False, default=str)
    )


class AutoBangumiMCP(MCPServer):
    """Built-in tools and resources use MCPServer's registry; plugin ones are read
    from the extension registry each time."""

    async def list_tools(self) -> list[types.Tool]:
        return await super().list_tools() + list_plugin_tools()

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context | None = None,
    ) -> types.CallToolResult:
        # Results are serialized uniformly as one piece of JSON text; built-in tools
        # are registered with structured_output off and declare no outputSchema
        logger.debug("Tool called: %s", name)
        try:
            handled, result = await call_plugin_tool(name, arguments)
            if not handled:
                result = await self._tool_manager.call_tool(
                    name, arguments, context or Context(mcp_server=self)
                )
        except Exception as e:
            logger.exception("Tool %s failed", name)
            # MCPServer wraps exceptions raised by tools in ToolError; the original
            # is in __cause__
            error = e.__cause__ or e
            return types.CallToolResult(
                content=[_text({"error": str(error)})], is_error=True
            )
        return types.CallToolResult(content=[_text(result)])

    async def list_resources(self) -> list[types.Resource]:
        return await super().list_resources() + list_plugin_resources()

    async def read_resource(
        self, uri: AnyUrl | str, context: Context | None = None
    ) -> Iterable[ReadResourceContents] | types.InputRequiredResult:
        logger.debug("Resource read: %s", uri)
        try:
            handled, content = await read_plugin_resource(str(uri))
        except Exception as e:
            logger.warning("Plugin resource %s failed: %s", uri, e)
            raise ResourceError(str(e) or type(e).__name__) from e
        if not handled:
            return await super().read_resource(uri, context)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False, default=str)
        return [ReadResourceContents(content=content, mime_type=None)]


mcp = AutoBangumiMCP("autobangumi")


def create_mcp_starlette_app(ctx=None) -> Starlette:
    """Build and return the MCP Starlette sub-application.

    There is a single Streamable HTTP endpoint ``/mcp`` (GET / POST / DELETE). Each
    call creates a new session manager; the caller must run
    ``mcp.session_manager.run()`` in the app lifespan.

    ``ctx`` is the application :class:`AppContext`; it is stored so status
    tools/resources can report live program state. Access control
    (``McpAccessMiddleware``) is wrapped around the /mcp route by ``main.py`` and
    takes effect before this function.
    """
    set_context(ctx)
    app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        # The default host=127.0.0.1 enables DNS rebinding protection and only
        # allows localhost Host headers, so LAN addresses and reverse proxy domains
        # would be rejected (421). Access control is handled by McpAccessMiddleware's
        # IP allowlist and token, same as the former SSE endpoint
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )
    return app
