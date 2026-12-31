"""Install pipeline for signed catalog sources (design doc 2.4), shared by LLM and

The security boundary matches the update system:

1. ``catalog.json`` itself is signature-checked (no index tampering / downgrade);
2. every plugin zip is checked for sha256 + ed25519 signature; unsigned / bad
   signatures are rejected;
3. ``_safe_extract`` prevents zip-slip;
4. only after each manifest passes validation is it written to
   ``<root>/<id>/<version>/`` and the version pointer ``installed.json``.

Plugin dependencies are limited to stdlib and packages the host has; no pip install.

``SignedCatalogInstaller`` is the shared download / verify / unpack / write part;
subclasses choose the release tag, manifest format and post-install refresh:
``PluginInstaller`` installs general plugins (``plugins`` tag, ``plugin.toml``
manifest); the LLM provider plugin installer is in ``module.llm_plugins``.
"""

import asyncio
import hashlib
import json
import logging
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import httpx2
import semver

from ab_sdk.manifest import ID_RE, MANIFEST_NAME, RESERVED_IDS, check
from module.plugin.loader import BUILTIN_ROOT, INSTALLED_FILE, installed_version
from module.update.signing import DEFAULT_PUBKEY_PATH, verify_bundle_signature

logger = logging.getLogger(__name__)

# Where the plugin directory and catalog are hosted.
GITHUB_OWNER = "EstrellaXD"
GITHUB_REPO = "Auto_Bangumi"
_DL_HEADERS = {"User-Agent": "AutoBangumi-Plugins"}
DEFAULT_PLUGINS_ROOT = Path("config") / "plugins"
# Public key of the general plugin catalog (a key separate from online updates; the
# private key is CI's PLUGIN_SIGNING_KEY): a plugin signature only means "a maintainer
# reviewed this code" and cannot approve update packages. It lives in module/ so it
# ships with the online update package (itself verified with the update key), letting
# old images verify the catalog after an update
PLUGIN_PUBKEY_PATH = Path(__file__).with_name("ab_plugin_pubkey.pem")


def release_base(tag: str) -> str:
    return f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/{tag}"


def meets_min_version(app_version: str, min_ab: str) -> bool:
    """Whether app_version meets min_ab. Non-semver dev builds (DEV_VERSION) pass."""
    try:
        return semver.VersionInfo.parse(app_version).compare(min_ab) >= 0
    except ValueError:
        return True


@dataclass
class InstallResult:
    success: bool
    version: str = ""
    message: str = ""


def safe_extract(zip_path: Path, dest: Path) -> None:
    """Extract zip into dest, rejecting absolute paths / `..` escapes (zip-slip)."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            target = (dest / member).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"Unsafe path in plugin: {member}")
        zf.extractall(dest)


class SignedCatalogInstaller:
    tag: ClassVar[str]
    catalog_schema: ClassVar[int]
    # Manifest filename in the version directory; on uninstall it confirms that the
    # directory belongs to this installer
    manifest_name: ClassVar[str]

    def __init__(
        self,
        *,
        root: Path | None = None,
        pubkey_path: Path | None = None,
        client: httpx2.AsyncClient | None = None,
        app_version: str = "0.0.0",
    ) -> None:
        self.root = root if root is not None else DEFAULT_PLUGINS_ROOT
        self.pubkey_path = pubkey_path or DEFAULT_PUBKEY_PATH
        self._client = client
        self.app_version = app_version
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------ Subclass hooks

    def _reject_reason(self, plugin_id: str) -> str | None:
        """Why this id may not be installed / uninstalled (e.g. clashes a builtin)."""
        raise NotImplementedError

    def _validate_manifest(self, unpacked: Path, entry: dict[str, Any]) -> str | None:
        """Whether the unpacked manifest matches the catalog entry and is usable;
        returns a description of the problem, or None if it passes."""
        raise NotImplementedError

    def _check_entry(self, entry: dict[str, Any]) -> str | None:
        """Pre-download check of the catalog entry; default: host version only."""
        min_ab = entry.get("min_ab_version", "0.0.0")
        if not meets_min_version(self.app_version, min_ab):
            return f"Plugin requires AutoBangumi >= {min_ab}"
        return None

    def _reload(self, plugin_id: str) -> None:
        """Let the host see changes after install / uninstall (e.g. refresh caches);
        nothing by default."""

    # ------------------------------------------------------------ Download

    async def _get_client(self) -> httpx2.AsyncClient:
        if self._client is not None:
            return self._client
        from module.network.request_url import get_shared_client

        return await get_shared_client()

    async def _download_bytes(self, url: str) -> bytes:
        client = await self._get_client()
        resp = await client.get(url, headers=_DL_HEADERS)
        resp.raise_for_status()
        return resp.content

    async def _download_text(self, url: str) -> str:
        client = await self._get_client()
        resp = await client.get(url, headers=_DL_HEADERS)
        resp.raise_for_status()
        return resp.text

    async def fetch_catalog(self) -> list[dict]:
        """Fetch and verify catalog.json and return the plugin entries."""
        base = release_base(self.tag)
        catalog_bytes = await self._download_bytes(f"{base}/catalog.json")
        sig = await self._download_text(f"{base}/catalog.json.sig")
        tmp = self.root / ".catalog.json"
        self.root.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(catalog_bytes)
        try:
            if not verify_bundle_signature(tmp, sig, self.pubkey_path):
                raise ValueError("catalog signature verification failed")
        finally:
            tmp.unlink(missing_ok=True)
        catalog = json.loads(catalog_bytes)
        if (
            not isinstance(catalog, dict)
            or catalog.get("schema") != self.catalog_schema
        ):
            raise ValueError("Unsupported catalog schema")
        plugins = catalog.get("plugins", [])
        return plugins if isinstance(plugins, list) else []

    # ------------------------------------------------------------ Install

    async def install(
        self, plugin_id: str, expected_version: str | None = None
    ) -> InstallResult:
        """expected_version: the version the user confirmed; refuse to install if the
        catalog has moved to another one, so unreviewed permissions are never
        installed."""
        async with self._lock:
            try:
                return await self._install(plugin_id, expected_version)
            except Exception as e:
                logger.warning("Plugin install failed for %s: %s", plugin_id, e)
                return InstallResult(success=False, message=str(e))

    async def _install(
        self, plugin_id: str, expected_version: str | None
    ) -> InstallResult:
        if reason := self._check_id(plugin_id):
            return InstallResult(success=False, message=reason)
        catalog = await self.fetch_catalog()
        entry = next((p for p in catalog if p.get("id") == plugin_id), None)
        if entry is None:
            return InstallResult(
                success=False, message=f"Plugin not found in catalog: {plugin_id}"
            )
        if problem := self._check_entry(entry):
            return InstallResult(success=False, message=problem)
        version = entry.get("version", "")
        if expected_version is not None and version != expected_version:
            return InstallResult(
                success=False,
                message=f"Catalog version changed to {version}, please review again",
            )

        base = release_base(self.tag)
        asset = entry.get("asset") or f"{plugin_id}-{version}.zip"
        zip_bytes = await self._download_bytes(f"{base}/{asset}")
        if hashlib.sha256(zip_bytes).hexdigest() != entry.get("sha256"):
            return InstallResult(
                success=False, message="Plugin sha256 checksum mismatch"
            )

        staging = self.root / ".staging" / plugin_id
        staging.parent.mkdir(parents=True, exist_ok=True)
        zip_path = self.root / ".staging" / f"{plugin_id}.zip"
        zip_path.write_bytes(zip_bytes)
        sig = await self._download_text(f"{base}/{asset}.sig")
        if not verify_bundle_signature(zip_path, sig, self.pubkey_path):
            zip_path.unlink(missing_ok=True)
            return InstallResult(success=False, message="Plugin signature invalid")

        safe_extract(zip_path, staging)
        zip_path.unlink(missing_ok=True)

        problem = self._validate_manifest(staging, entry)
        if problem:
            shutil.rmtree(staging, ignore_errors=True)
            return InstallResult(success=False, message=problem)

        # promote: <root>/<id>/<version>/ + installed.json
        target = self.root / plugin_id / version
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staging), str(target))
        (self.root / plugin_id / INSTALLED_FILE).write_text(
            json.dumps({"version": version}), encoding="utf-8"
        )

        self._reload(plugin_id)
        return InstallResult(success=True, version=version)

    async def uninstall(self, plugin_id: str) -> InstallResult:
        async with self._lock:
            if reason := self._check_id(plugin_id):
                return InstallResult(success=False, message=reason)
            if reason := self._uninstall_reject_reason(plugin_id):
                return InstallResult(success=False, message=reason)
            shutil.rmtree(self.root / plugin_id, ignore_errors=True)
            await self._after_uninstall(plugin_id)
            self._reload(plugin_id)
            return InstallResult(success=True)

    def _check_id(self, plugin_id: str) -> str | None:
        """Why the id is invalid or may not be installed / uninstalled; else None."""
        # Also blocks "local" (local plugin directory) and path traversal: the id is
        # joined into a filesystem path
        if not ID_RE.match(plugin_id) or plugin_id in RESERVED_IDS:
            return f"Invalid plugin id: {plugin_id}"
        return self._reject_reason(plugin_id)

    def _uninstall_reject_reason(self, plugin_id: str) -> str | None:
        # Only delete directories installed by this installer (installed.json points
        # to a version directory holding this class's manifest); never touch anything
        # else under config/plugins/: local plugins or the other installer's plugins
        version = installed_version(self.root, plugin_id)
        if (
            not version
            or not (self.root / plugin_id / version / self.manifest_name).is_file()
        ):
            return f"Plugin not installed: {plugin_id}"
        return None

    async def _after_uninstall(self, plugin_id: str) -> None:
        """Clean up other plugin data (e.g. secrets) on uninstall; none by default."""


class PluginInstaller(SignedCatalogInstaller):
    """General plugins (``plugin.toml``): installed from the ``plugins`` tag into
    ``config/plugins/<id>/``.

    ``catalog.json`` entries: ``id``, ``name``, ``version``, ``kind``,
    ``extension_points``, ``sdk``, ``min_ab_version``, ``asset``, ``sha256``,
    ``description``. The zip content sits at the zip root (``ab-plugin pack`` output).
    """

    tag = "plugins"
    catalog_schema = 2
    manifest_name = MANIFEST_NAME

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("pubkey_path", PLUGIN_PUBKEY_PATH)
        super().__init__(**kwargs)

    def _reject_reason(self, plugin_id: str) -> str | None:
        if (BUILTIN_ROOT / plugin_id).is_dir():
            return f"{plugin_id} is a builtin plugin"
        return None

    def _validate_manifest(self, unpacked: Path, entry: dict[str, Any]) -> str | None:
        parsed, problems = check(unpacked)
        if parsed is None or problems:
            return "; ".join(problems)
        if parsed.id != entry.get("id"):
            return "Plugin id mismatch between catalog and manifest"
        if parsed.version != entry.get("version"):
            return "Plugin version mismatch between catalog and manifest"
        return None
