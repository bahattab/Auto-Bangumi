import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel, ValidationError

from ab_sdk import points
from module.conf import VERSION, settings
from module.core import AppContext
from module.plugin.host import plugin_provider_ids
from module.plugin.installer import PluginInstaller
from module.plugin.loader import CATALOG_ROOT, installed_version
from module.plugin.manifest import UiSlot
from module.plugin.secrets import mask_options, restore_options
from module.security.api import get_current_user

from .deps import get_context

router = APIRouter(
    prefix="/plugins", tags=["plugins"], dependencies=[Depends(get_current_user)]
)
logger = logging.getLogger(__name__)


class PluginInfo(BaseModel):
    id: str
    name: str
    version: str
    source: str
    signed: bool
    state: str
    enabled: bool
    description: str
    permissions: list[str]
    error: str | None
    config_schema: dict[str, Any] | None
    options: dict[str, Any]
    # Provider ids currently registered by this plugin (per extension point, non-empty
    # ones only); empty when not enabled
    providers: dict[str, list[str]]


class PluginsOverview(BaseModel):
    allow_unsigned: bool
    plugins: list[PluginInfo]


class PluginUpdate(BaseModel):
    enabled: bool | None = None
    options: dict[str, Any] | None = None


class PluginsSettingsUpdate(BaseModel):
    allow_unsigned: bool


class CatalogEntry(BaseModel):
    """A plugin in the signed catalog, plus the locally installed version."""

    id: str
    name: str = ""
    version: str
    kind: str = "plugin"
    extension_points: list[str] = []
    description: str = ""
    # ab_sdk version range the plugin depends on (sdk in the manifest)
    sdk: str = ""
    min_ab_version: str = "0.0.0"
    authors: list[str] = []
    permissions: list[str] = []
    has_web: bool = False
    # Source location: author repository and pinned commit (plugin market index entry)
    repo: str = ""
    commit: str = ""
    # Subdirectory of the plugin in the repository, "." for the repository root
    path: str = "."
    readme: str = ""
    installed_version: str | None
    # Catalog version is newer than installed (PEP 440 order); False on catalog
    # rollback
    update_available: bool = False


class PluginUiSlot(BaseModel):
    plugin_id: str
    slot: UiSlot
    element: str
    # Relative to the plugin root, fetched via GET /plugins/<plugin_id>/<entry>
    entry: str
    title: dict[str, str]


# Extension points the settings page cares about, where plugins supply Providers
_PROVIDER_POINTS = (
    points.DOWNLOADER,
    points.NOTIFIER,
    points.SEARCH_SITE,
    points.METADATA_PROVIDER,
    points.RENAME_STRATEGY,
)

# Module scripts require a JavaScript MIME type; mimetypes results depend on system
# configuration, so fix it here
_MEDIA_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
}


def _overview(ctx: AppContext) -> PluginsOverview:
    conf = settings.plugins
    plugins = []
    for status in ctx.plugins.statuses():
        info: dict[str, Any] = vars(status) | {
            "options": mask_options(
                conf.options.get(status.id, {}), status.config_schema
            ),
            "providers": {
                point: ids
                for point in _PROVIDER_POINTS
                if (ids := plugin_provider_ids(point, status.id))
            },
        }
        plugins.append(PluginInfo(**info))
    return PluginsOverview(allow_unsigned=conf.allow_unsigned, plugins=plugins)


async def _save_and_apply(ctx: AppContext) -> None:
    # Same as /config/update: after saving, reapply everything via reload_settings
    await asyncio.to_thread(settings.save)
    await ctx.reload_settings()


@router.get("", response_model=PluginsOverview)
async def list_plugins(ctx: AppContext = Depends(get_context)):
    """Discovered plugins, runtime status, config form schema and current (masked)
    config."""
    return _overview(ctx)


@router.get("/catalog", response_model=list[CatalogEntry])
async def get_catalog():
    """Plugins installable from the signed catalog (GitHub release ``plugins``)."""
    try:
        entries = await PluginInstaller(app_version=VERSION).fetch_catalog()
    except Exception as e:
        logger.warning("Plugin catalog unavailable: %s", e)
        raise HTTPException(
            status_code=502, detail=f"Plugin catalog unavailable: {e}"
        ) from None
    result = []
    for entry in entries:
        current = installed_version(CATALOG_ROOT, entry["id"])
        result.append(
            CatalogEntry(
                **entry,
                installed_version=current,
                update_available=current is not None
                and _newer(entry["version"], current),
            )
        )
    return result


def _newer(version: str, than: str) -> bool:
    try:
        return Version(version) > Version(than)
    except InvalidVersion:
        return version != than


@router.get("/ui", response_model=list[PluginUiSlot])
async def list_plugin_ui(ctx: AppContext = Depends(get_context)):
    """Frontend mount points declared by enabled plugins (``[[plugin.ui]]`` in the
    manifest)."""
    return [
        PluginUiSlot(plugin_id=plugin_id, **ui.model_dump())
        for plugin_id, ui in ctx.plugins.ui_slots()
    ]


@router.get("/{plugin_id}/web/{path:path}", include_in_schema=False)
async def plugin_web_file(
    plugin_id: str, path: str, ctx: AppContext = Depends(get_context)
):
    """Static files under an enabled plugin's ``web/`` directory (ES modules of
    frontend components etc.).

    Login is required as with other APIs; the browser's ``<script type="module">`` /
    ``import()`` are same-origin requests and carry the session cookie.
    """
    web_dir = ctx.plugins.web_dir(plugin_id)
    if web_dir is not None:
        root = web_dir.resolve()
        target = (root / path).resolve()
        # Compare after resolve(): ``..`` and symlinks pointing outside the directory
        # are both rejected
        if target.is_relative_to(root) and target.is_file():
            return FileResponse(
                target,
                media_type=_MEDIA_TYPES.get(target.suffix),
                # File names do not change on plugin upgrade; revalidate by ETag
                # every time
                headers={"Cache-Control": "no-cache"},
            )
    raise HTTPException(status_code=404, detail="Not Found")


@router.put("/settings", response_model=PluginsOverview)
async def update_plugins_settings(
    body: PluginsSettingsUpdate, ctx: AppContext = Depends(get_context)
):
    settings.plugins.allow_unsigned = body.allow_unsigned
    await _save_and_apply(ctx)
    return _overview(ctx)


@router.put("/{plugin_id}", response_model=PluginsOverview)
async def update_plugin(
    plugin_id: str, body: PluginUpdate, ctx: AppContext = Depends(get_context)
):
    """Enable/disable a plugin or change its config; reapplied immediately after
    saving."""
    status = next((s for s in ctx.plugins.statuses() if s.id == plugin_id), None)
    if status is None:
        raise HTTPException(status_code=404, detail=f"Unknown plugin: {plugin_id}")
    conf = settings.plugins
    if body.options is not None:
        options = restore_options(
            dict(body.options), conf.options.get(plugin_id, {}), status.config_schema
        )
        try:
            ctx.plugins.validate_options(plugin_id, options)
        except ValidationError as e:
            raise HTTPException(
                status_code=422,
                # ctx may contain objects that are not JSON serializable, such as
                # ValueError
                detail=e.errors(include_url=False, include_context=False),
            ) from None
        conf.options[plugin_id] = options
    if body.enabled is not None:
        conf.enabled[plugin_id] = body.enabled
    await _save_and_apply(ctx)
    return _overview(ctx)


@router.post("/{plugin_id}/install", response_model=PluginsOverview)
async def install_plugin(
    plugin_id: str,
    version: str | None = None,
    ctx: AppContext = Depends(get_context),
):
    """Install (or upgrade) a plugin from the signed catalog and enable it: clicking
    install is the user's consent to run it. version is the one the user saw when
    confirming; refused if the catalog has changed."""
    result = await PluginInstaller(app_version=VERSION).install(plugin_id, version)
    if not result.success:
        raise HTTPException(status_code=400, detail=result.message)
    settings.plugins.enabled[plugin_id] = True
    await asyncio.to_thread(settings.save)
    # On upgrade the config snapshot is unchanged, so apply_settings would not reload;
    # reload by id instead
    await ctx.plugins.reload(plugin_id)
    return _overview(ctx)


@router.delete("/{plugin_id}", response_model=PluginsOverview)
async def uninstall_plugin(plugin_id: str, ctx: AppContext = Depends(get_context)):
    """Uninstall a plugin installed via the signed catalog; built-in and local
    plugins are not affected."""
    result = await PluginInstaller(app_version=VERSION).uninstall(plugin_id)
    if not result.success:
        raise HTTPException(status_code=400, detail=result.message)
    await ctx.plugins.reload(plugin_id)
    return _overview(ctx)


@router.get("/providers", response_model=dict[str, list[str]])
async def list_plugin_providers():
    """Provider ids supplied by plugins (per extension point); the settings page
    merges them into dropdown options."""
    return {point: plugin_provider_ids(point) for point in _PROVIDER_POINTS}
