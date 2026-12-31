import asyncio
import logging
import os
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import uvicorn
from anyio.abc import TaskGroup, TaskStatus
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from module.api import v1
from module.api.health import router as health_router
from module.conf import VERSION, settings, setup_logger
from module.core import AppContext
from module.mcp.security import McpAccessMiddleware

setup_logger(reset=True)
logger = logging.getLogger(__name__)
uvicorn_logging_config = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": logger.handlers,
    "loggers": {
        "uvicorn": {
            "level": logger.level,
        },
        "uvicorn.access": {
            "level": "WARNING",
        },
    },
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    ctx: AppContext = app.state.ctx
    # Run migrations before serving; failure here aborts boot loudly.
    await ctx.startup()
    # Plugins start after the migrations (which create their KV table) and before
    # the background tasks
    await ctx.plugins.start()
    # First run just created the DB — do not auto-start loops (matches the old
    # Program.startup early return); the user starts them after setup.
    if not ctx.first_run_boot:
        # start_tasks() itself schedules the downloader-wait + loop-start as a
        # supervised background task and returns immediately (CONTRACT #5),
        # so this does not block server startup.
        await ctx.start_tasks()
    # A sub-application does not run its own lifespan: the MCP session manager runs
    # in the task group provided here
    async with app.state.mcp.running():
        yield
    # Shutdown
    await ctx.stop()
    await ctx.plugins.stop()


class _LazyMcpApp:
    """Imports mcp, builds the sub-application and starts the session manager on the
    first /mcp request that passes access control.

    Most users do not use MCP, and not loading it at startup saves about 20 MB of
    memory. The session manager's run() holds an anyio task group that has to be
    entered and left in the same task, so it runs in the task group owned by the
    lifespan and is cancelled with it on shutdown.
    """

    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self._tasks: TaskGroup | None = None
        self._app: ASGIApp | None = None
        # Concurrent first requests build it only once
        self._lock = asyncio.Lock()

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        async with anyio.create_task_group() as tasks:
            self._tasks = tasks
            yield
            tasks.cancel_scope.cancel()
        # create_mcp_app creates a new session manager each time: rebuild on restart
        self._tasks = self._app = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self._app is None:
            async with self._lock:
                if self._app is None:
                    self._app = await self._build()
        await self._app(scope, receive, send)

    async def _build(self) -> ASGIApp:
        if self._tasks is None:
            raise RuntimeError(
                "MCP is only available while the app lifespan is running"
            )
        from module.mcp import create_mcp_app, mcp

        app = create_mcp_app(self._ctx)
        manager = mcp.session_manager

        async def serve(
            *, task_status: TaskStatus[None] = anyio.TASK_STATUS_IGNORED
        ) -> None:
            async with manager.run():
                task_status.started()
                await anyio.sleep_forever()

        await self._tasks.start(serve)
        return app


def create_app() -> FastAPI:
    ctx = AppContext.build(settings)
    app = FastAPI(lifespan=lifespan)
    app.state.ctx = ctx

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["*"],
    )

    # The middleware excludes SSE (text/event-stream) by default, so it is not buffered
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # mount routers
    app.include_router(v1, prefix="/api")

    # unauthenticated liveness probe, mounted at the app root (not /api) so
    # it stays reachable without auth for container/orchestrator health checks
    app.include_router(health_router)

    # MCP service (Streamable HTTP): a route, not a mount, so the endpoint is /mcp
    # itself (a mount only matches /mcp/..., and /mcp gets a 307 redirect to /mcp/).
    # Access control comes before the lazy build: rejected requests never load mcp
    app.state.mcp = _LazyMcpApp(ctx)
    app.router.routes.append(Route("/mcp", endpoint=McpAccessMiddleware(app.state.mcp)))

    return app


app = create_app()


_POSTERS_BASE = Path("data/posters").resolve()


@app.get("/posters/{path:path}", tags=["posters"])
def posters(path: str):
    resolved = (_POSTERS_BASE / path).resolve()
    if not resolved.is_relative_to(_POSTERS_BASE):
        return HTMLResponse(status_code=403)
    return FileResponse(str(resolved))


# Front-end plugin components share the origin of the host (section 3.8), so only
# scripts from this site may load: remote and inline scripts are refused. Applied to
# the front-end files only, because the Swagger page at /docs needs inline scripts
# and a CDN.
def _spa_headers(request: Request, response: Response) -> None:
    response.headers["Content-Security-Policy"] = "script-src 'self'"
    # The entry HTML (including deep links that fall back to index.html, i.e. paths
    # whose last segment has no extension) must be revalidated every time, or it would
    # refer to old hashed files that are gone. File names under assets/ carry a content
    # hash and can be cached forever; fonts/, images/ and so on do not, so no header is
    # set. Only path segments are checked, so a root_path prefix works too.
    path = request.url.path
    last = path.rsplit("/", 1)[-1]
    if "." not in last or last.endswith(".html"):
        response.headers["Cache-Control"] = "no-cache"
    elif "/assets/" in path:
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"


def mount_webui(app: FastAPI, dist: Path) -> None:
    # Front-end routes have the lowest priority and apply only when no path operation
    # or mount matches. Browser navigation (Accept: text/html) to an unknown path falls
    # back to index.html; other requests get a 404
    web = APIRouter(dependencies=[Depends(_spa_headers)])
    web.frontend("/", directory=dist)
    app.include_router(web)


if VERSION != "DEV_VERSION":
    # The Windows executable unpacks the web UI to sys._MEIPASS
    mount_webui(app, Path(getattr(sys, "_MEIPASS", ".")) / "dist")

else:

    @app.get("/", status_code=302, tags=["html"])
    def index():
        return RedirectResponse("/docs")


def serve() -> None:
    host = "::" if os.getenv("IPV6") else os.getenv("HOST", "0.0.0.0")
    uvicorn.run(
        app,
        host=host,
        port=settings.program.webui_port,
        log_config=uvicorn_logging_config,
        # Native SSE has no shutdown listener: an open event stream would delay the
        # exit until the browser disconnects. Limit the wait so that /shutdown and
        # the restart after an update finish on time
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    serve()
