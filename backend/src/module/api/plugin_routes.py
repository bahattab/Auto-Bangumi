"""Dispatch endpoint for plugin REST routes:
``/api/v1/plugins/{plugin_id}/{path:path}``.

Authentication is enforced here as a route dependency (``get_current_user``), which
plugin routes cannot bypass, so they cannot register anonymous endpoints. Requests
are forwarded to the plugin's routes in ``AppContext.plugin_routes``; 404 is returned
when the plugin is not enabled or provides no routes.

The route needs at least one segment after ``/plugins/<id>/`` (may be empty), so it
does not shadow ``GET /plugins``, ``PUT /plugins/settings``,
``GET /plugins/providers`` and ``PUT /plugins/{id}`` in ``module/api/plugins.py``.
"""

from fastapi import APIRouter, Depends, HTTPException
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from module.core import AppContext
from module.core.plugin_routes import PluginRoutes
from module.security.api import get_current_user

from .deps import get_context

router = APIRouter(prefix="/plugins", tags=["plugins"])

_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]


class _Forward(Response):
    """Hand the current request as is to the plugin routes, which send the response
    themselves.

    The request body has not been read (the endpoint declares no body parameter), so
    the plugin routes can read it normally.
    """

    def __init__(self, routes: PluginRoutes, plugin_id: str, sub_path: str) -> None:
        super().__init__()
        self._routes = routes
        self._plugin_id = plugin_id
        self._sub_path = sub_path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path: str = scope["path"]
        # Same as Starlette Mount: path stays complete, root_path points to the mount
        # prefix, and plugin routes match on ``path - root_path`` (the part after
        # /api/v1/plugins/<id>)
        child = {
            k: v
            for k, v in scope.items()
            if k not in ("route", "endpoint", "path_params", "router")
        }
        child["root_path"] = path[: len(path) - len(self._sub_path)]
        handled = await self._routes.dispatch(self._plugin_id, child, receive, send)
        if not handled:
            raise HTTPException(status_code=404, detail="Not Found")


@router.api_route(
    "/{plugin_id}/{path:path}",
    methods=_METHODS,
    dependencies=[Depends(get_current_user)],
    include_in_schema=False,
)
async def plugin_route(
    plugin_id: str, path: str, ctx: AppContext = Depends(get_context)
):
    """Forward to the routes that plugin ``plugin_id`` provides via
    ``points.API_ROUTER``."""
    routes = ctx.plugin_routes
    if plugin_id not in routes.plugin_ids():
        raise HTTPException(
            status_code=404, detail=f"Unknown plugin route: {plugin_id}"
        )
    return _Forward(routes, plugin_id, "/" + path)
