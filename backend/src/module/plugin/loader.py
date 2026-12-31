"""Plugin discovery and code loading.

Sources (highest priority first; for the same id only the top source is used):

- ``builtin``: ``module/plugins/builtin/<id>/``, shipped with the image
- ``catalog``: ``config/plugins/<id>/<version>/`` installed from the signed catalog
  by the installer, version chosen by ``installed.json``
- ``local``: ``config/plugins/local/<id>/``, user development, unsigned
- ``pip``: ``autobangumi.plugins`` entry point, unsigned

Directory plugins are loaded as package ``ab_plugin_<id>``, so relative imports work
inside them; pure-Python dependencies under ``vendor/`` are appended to the end of
``sys.path`` (host dependencies win).
"""

import importlib
import importlib.metadata
import importlib.resources
import importlib.util
import json
import logging
import sys
import types
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ab_sdk import Plugin

from .manifest import (
    MANIFEST_NAME,
    ManifestError,
    PluginManifest,
    load_manifest,
    native_files,
    parse_manifest,
)

logger = logging.getLogger(__name__)

PluginSource = Literal["builtin", "catalog", "local", "pip"]

BUILTIN_ROOT = Path(__file__).resolve().parent.parent / "plugins" / "builtin"
CATALOG_ROOT = Path("config") / "plugins"
LOCAL_ROOT = CATALOG_ROOT / "local"
INSTALLED_FILE = "installed.json"
ENTRY_POINT_GROUP = "autobangumi.plugins"


class PluginLoadError(Exception):
    pass


@dataclass
class PluginCandidate:
    manifest: PluginManifest
    source: PluginSource
    load: Callable[[], type[Plugin[Any]]]
    unload: Callable[[], None] = lambda: None
    # Plugin root (web/ static assets are read from here); None if the pip package is
    # not on the filesystem
    root: Path | None = None

    @property
    def signed(self) -> bool:
        return self.source in ("builtin", "catalog")


@dataclass(frozen=True)
class DiscoveryError:
    location: str
    error: str


def discover(
    *,
    builtin_root: Path = BUILTIN_ROOT,
    catalog_root: Path = CATALOG_ROOT,
    local_root: Path = LOCAL_ROOT,
    entry_point_group: str = ENTRY_POINT_GROUP,
) -> tuple[list[PluginCandidate], list[DiscoveryError]]:
    """Scan all sources and parse manifests. Directory sources run no plugin code; the
    pip source imports the top-level package to read its manifest (only happens when
    the user installed that package)."""
    found: dict[str, PluginCandidate] = {}
    errors: list[DiscoveryError] = []

    def add(candidate: PluginCandidate) -> None:
        pid = candidate.manifest.id
        if pid in found:
            logger.warning(
                "[Plugin] %s exists in both %s and %s; using %s",
                pid,
                found[pid].source,
                candidate.source,
                found[pid].source,
            )
            return
        found[pid] = candidate

    dirs_by_source: list[tuple[PluginSource, list[Path]]] = [
        ("builtin", _plugin_dirs(builtin_root)),
        ("catalog", _installed_dirs(catalog_root)),
        ("local", _plugin_dirs(local_root)),
    ]
    for source, plugin_dirs in dirs_by_source:
        for plugin_dir in plugin_dirs:
            try:
                add(_directory_candidate(plugin_dir, source))
            except ManifestError as e:
                errors.append(DiscoveryError(str(plugin_dir), str(e)))
    for ep in importlib.metadata.entry_points(group=entry_point_group):
        try:
            add(_entry_point_candidate(ep))
        except (ManifestError, PluginLoadError) as e:
            errors.append(DiscoveryError(f"entry point {ep.name}", str(e)))
    for error in errors:
        logger.warning("[Plugin] skipping %s: %s", error.location, error.error)
    return list(found.values()), errors


def _plugin_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if (p / MANIFEST_NAME).is_file())


def installed_version(root: Path, plugin_id: str) -> str | None:
    """Version pointed to by ``<root>/<id>/installed.json``; None if not installed or
    the pointer is corrupt."""
    try:
        data = json.loads((root / plugin_id / INSTALLED_FILE).read_text("utf-8"))
        return str(data["version"])
    except OSError, ValueError, KeyError, TypeError:
        return None


def _installed_dirs(root: Path) -> list[Path]:
    """Installed signed-catalog plugins: version directories from ``installed.json``.

    root also holds the local plugin directory ``local`` and LLM provider plugins
    (``plugin.json``, no ``plugin.toml``); neither are plugins here."""
    if not root.is_dir():
        return []
    dirs = []
    for plugin_root in sorted(root.iterdir()):
        version = installed_version(root, plugin_root.name)
        if version and (plugin_root / version / MANIFEST_NAME).is_file():
            dirs.append(plugin_root / version)
    return dirs


# ---------------------------------------------------------------- directory


def _directory_candidate(plugin_dir: Path, source: PluginSource) -> PluginCandidate:
    manifest = load_manifest(plugin_dir)
    # Signed-catalog version dirs are <id>/<version>; the id is the parent dir name
    dir_id = plugin_dir.parent.name if source == "catalog" else plugin_dir.name
    if dir_id != manifest.id:
        raise ManifestError(
            f"{plugin_dir}: directory name must match the manifest id ({manifest.id})"
        )
    package = "ab_plugin_" + manifest.id.replace("-", "_")
    return PluginCandidate(
        manifest=manifest,
        source=source,
        load=lambda: _load_directory(plugin_dir, manifest, package),
        unload=lambda: _unload_package(package, plugin_dir),
        root=plugin_dir,
    )


def _load_directory(
    plugin_dir: Path, manifest: PluginManifest, package: str
) -> type[Plugin[Any]]:
    _reject_native_code(plugin_dir)
    # Re-import from disk on every load so a reload after a config change gets new code
    _unload_package(package, plugin_dir)
    _activate_vendor(plugin_dir, manifest.id)
    pkg = types.ModuleType(package)
    pkg.__path__ = [str(plugin_dir)]
    pkg.__package__ = package
    sys.modules[package] = pkg
    importlib.invalidate_caches()
    try:
        module = importlib.import_module(f"{package}.{manifest.entry_module}")
    except Exception as e:
        _unload_package(package, plugin_dir)
        raise PluginLoadError(f"Failed to import {manifest.entry_module}: {e}") from e
    return _resolve_class(module, manifest)


def _reject_native_code(plugin_dir: Path) -> None:
    if native := native_files(plugin_dir):
        raise PluginLoadError(
            f"Plugin contains native extension {native[0]}; only pure Python is allowed"
        )


def _activate_vendor(plugin_dir: Path, plugin_id: str) -> None:
    vendor = plugin_dir / "vendor"
    if not vendor.is_dir() or str(vendor) in sys.path:
        return
    for entry in vendor.iterdir():
        name = entry.stem if entry.suffix == ".py" else entry.name
        if not name.isidentifier():
            continue
        if importlib.util.find_spec(name) is not None:
            logger.warning(
                "[Plugin:%s] %s in vendor clashes with an installed package of the "
                "same name; using the installed version",
                plugin_id,
                name,
            )
    sys.path.append(str(vendor))


def _unload_package(package: str, plugin_dir: Path) -> None:
    for name in [n for n in sys.modules if n == package or n.startswith(package + ".")]:
        del sys.modules[name]
    vendor = str(plugin_dir / "vendor")
    if vendor in sys.path:
        sys.path.remove(vendor)


# ---------------------------------------------------------------- entry point


def _entry_point_candidate(ep: importlib.metadata.EntryPoint) -> PluginCandidate:
    top_package = ep.module.split(".", 1)[0]
    try:
        # Reading package files runs the package's top-level code, so syntax errors,
        # missing dependencies etc. surface here
        package_files = importlib.resources.files(top_package)
    except Exception as e:
        raise PluginLoadError(f"Failed to import {top_package}: {e}") from e
    try:
        text = (package_files / MANIFEST_NAME).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise PluginLoadError(
            f"Cannot read {MANIFEST_NAME} inside package {top_package}: {e}"
        ) from e
    manifest = parse_manifest(text, f"{top_package}/{MANIFEST_NAME}")

    def load() -> type[Plugin[Any]]:
        try:
            obj = ep.load()
        except Exception as e:
            raise PluginLoadError(f"Failed to load entry point {ep.value}: {e}") from e
        return _check_class(obj, manifest)

    return PluginCandidate(
        manifest=manifest,
        source="pip",
        load=load,
        # zip and other non-filesystem installs have no web/ directory to serve
        root=package_files if isinstance(package_files, Path) else None,
    )


# ---------------------------------------------------------------- helpers


def _resolve_class(
    module: types.ModuleType, manifest: PluginManifest
) -> type[Plugin[Any]]:
    obj = getattr(module, manifest.entry_class, None)
    if obj is None:
        raise PluginLoadError(f"{manifest.entry} does not exist")
    return _check_class(obj, manifest)


def _check_class(obj: object, manifest: PluginManifest) -> type[Plugin[Any]]:
    if not (isinstance(obj, type) and issubclass(obj, Plugin)):
        raise PluginLoadError(f"{manifest.entry} is not a subclass of ab_sdk.Plugin")
    return obj
