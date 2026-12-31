"""MCP (Model Context Protocol) server for AutoBangumi.

Exposes anime subscriptions, RSS feeds, and download status to MCP clients
(e.g. Claude Desktop) over a local-network-restricted Streamable HTTP endpoint.

Usage::

    from module.mcp import create_mcp_app

    app = create_mcp_app(ctx)  # returns a Starlette ASGI app, route it at /mcp

``mcp`` and ``create_mcp_app`` are imported only on first access (the mcp library is
heavy): at startup main uses only ``module.mcp.security`` and does not load it.
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .server import create_mcp_starlette_app as create_mcp_app
    from .server import mcp


def __getattr__(name: str) -> Any:
    if name not in ("mcp", "create_mcp_app"):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    # Importing registers the built-in tools and resources
    from . import resources, tools
    from .server import create_mcp_starlette_app, mcp

    globals().update(mcp=mcp, create_mcp_app=create_mcp_starlette_app)
    return globals()[name]
