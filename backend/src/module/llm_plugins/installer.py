"""LLM provider plugin install pipeline (download / verify / unpack come from
``module.plugin.installer``).

LLM plugins still use the ``plugin.json`` manifest and are published under the
``llm-plugins`` tag; general plugins use ``module.plugin.installer.PluginInstaller``.
"""

import json
from pathlib import Path
from typing import Any

from module.database import Database
from module.plugin.installer import (
    DEFAULT_PLUGINS_ROOT,
    InstallResult,
    SignedCatalogInstaller,
    meets_min_version,
)

__all__ = ["DEFAULT_PLUGINS_ROOT", "InstallResult", "PluginInstaller"]

_MANIFEST_SCHEMA = 1


class PluginInstaller(SignedCatalogInstaller):
    tag = "llm-plugins"
    catalog_schema = _MANIFEST_SCHEMA
    manifest_name = "plugin.json"

    def _reject_reason(self, plugin_id: str) -> str | None:
        from module.parser.analyser.providers.builtin import BUILTIN
        from module.parser.analyser.providers.presets import PRESET_ADAPTERS

        if plugin_id in BUILTIN or plugin_id in PRESET_ADAPTERS:
            return f"{plugin_id} is a builtin provider"
        return None

    def _validate_manifest(self, unpacked: Path, entry: dict[str, Any]) -> str | None:
        manifest = json.loads((unpacked / "plugin.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("plugin.json is not an object")
        if manifest.get("schema") != _MANIFEST_SCHEMA:
            return "Unsupported plugin manifest schema"
        if manifest.get("id") != entry.get("id"):
            return "Plugin id mismatch between catalog and manifest"
        if ":" not in manifest.get("entry", ""):
            return "Invalid plugin entry"
        min_ab = manifest.get("min_ab_version", "0.0.0")
        if not meets_min_version(self.app_version, min_ab):
            return f"Plugin requires AutoBangumi >= {min_ab}"
        return None

    def _reload(self, plugin_id: str) -> None:
        from module.parser import title_parser
        from module.parser.analyser.providers.registry import registry

        # Make the global registry scan this installer's plugin root (in production
        # both default to config/plugins; this also aligns them for tmp_path tests).
        registry._plugins_root = self.root
        registry.invalidate(plugin_id)
        title_parser.reset_cache()

    async def _after_uninstall(self, plugin_id: str) -> None:
        async with Database() as db:
            await db.llm_credential.delete(plugin_id)
