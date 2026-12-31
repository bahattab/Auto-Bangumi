"""LLM provider registry: single entry for built-in adapters, base_url presets,
installed plugins and extension plugins.

Extension plugins are adapters registered through ``ab_sdk`` as
``points.LLM_PROVIDER`` (follow plugin enable/disable,
not cached); installed plugins are the old signed LLM plugin directories
(config/plugins/<id>/<version>/).

- ``list_infos()`` reads only static descriptions (built-ins/presets: info;
plugins: manifest,
  so the first call imports no plugin Python);
- ``resolve()`` returns the adapter class; plugins are imported on first resolve
(lazy loading);
- ``invalidate()`` drops the plugin cache after install/uninstall/upgrade.
"""

import json
import logging
from pathlib import Path

from ab_sdk import points

from .base import LLMProviderAdapter, ProviderInfo
from .builtin import BUILTIN
from .presets import PRESET_ADAPTERS

logger = logging.getLogger(__name__)


class ProviderRegistry:
    def __init__(self, plugins_root: Path | None = None) -> None:
        # Resolve the default only when used, to avoid touching the filesystem at import
        self._plugins_root = plugins_root
        self._plugin_cache: dict[str, type[LLMProviderAdapter]] = {}

    @property
    def plugins_root(self) -> Path:
        if self._plugins_root is not None:
            return self._plugins_root
        return Path("config") / "plugins"

    def _installed_manifests(self) -> dict[str, tuple[Path, dict]]:
        """Scan installed plugin dirs, return {id: (version dir, manifest)}; no code
        import."""
        result: dict[str, tuple[Path, dict]] = {}
        root = self.plugins_root
        if not root.exists():
            return result
        for plugin_dir in root.iterdir():
            if not plugin_dir.is_dir() or plugin_dir.name.startswith("."):
                continue
            pointer = plugin_dir / "installed.json"
            if not pointer.exists():
                continue
            try:
                version = json.loads(pointer.read_text(encoding="utf-8"))["version"]
                version_dir = plugin_dir / version
                # Generic plugins (plugin.toml) share this layout with LLM plugins; not
                # ours
                if (version_dir / "plugin.toml").exists():
                    continue
                manifest = json.loads(
                    (version_dir / "plugin.json").read_text(encoding="utf-8")
                )
            except Exception as e:
                logger.warning("Skipping broken plugin %s: %s", plugin_dir.name, e)
                continue
            result[manifest["id"]] = (version_dir, manifest)
        return result

    def list_infos(self) -> list[ProviderInfo]:
        """List static info of all providers (built-in → preset → installed plugins)."""
        infos = [cls.info for cls in (*BUILTIN.values(), *PRESET_ADAPTERS.values())]
        for plugin_id, (_, manifest) in self._installed_manifests().items():
            infos.append(
                ProviderInfo(
                    id=plugin_id,
                    display_name=manifest.get("name", plugin_id),
                    auth_kind=manifest.get("auth_kind", "api_key"),
                    builtin=False,
                    needs_base_url=manifest.get("needs_base_url", False),
                    default_model=manifest.get("default_model", ""),
                    plugin_version=manifest.get("version"),
                )
            )
        known = {info.id for info in infos}
        infos.extend(
            adapter_cls.info.model_copy(update={"builtin": False})
            for adapter_cls in self._extension_adapters().values()
            if adapter_cls.info.id not in known
        )
        return infos

    @staticmethod
    def _extension_adapters() -> dict[str, type[LLMProviderAdapter]]:
        """Adapter classes plugins registered as points.LLM_PROVIDER, indexed by id."""
        from module.plugin.host import provider_impls

        result: dict[str, type[LLMProviderAdapter]] = {}

        def valid(impl: object) -> bool:
            return isinstance(impl, type) and issubclass(impl, LLMProviderAdapter)

        for provider_id, adapter_cls in provider_impls(
            points.LLM_PROVIDER, valid
        ).items():
            if adapter_cls.info.id != provider_id:
                logger.warning(
                    "LLM provider %s declares info.id=%s; skipped",
                    provider_id,
                    adapter_cls.info.id,
                )
                continue
            result[provider_id] = adapter_cls
        return result

    def resolve(self, provider_id: str) -> type[LLMProviderAdapter]:
        """Resolve the adapter class by id; ValueError for unknown ids."""
        adapter_cls = BUILTIN.get(provider_id) or PRESET_ADAPTERS.get(provider_id)
        if adapter_cls is not None:
            return adapter_cls
        if provider_id in self._plugin_cache:
            return self._plugin_cache[provider_id]
        installed = self._installed_manifests().get(provider_id)
        if installed is not None:
            from module.llm_plugins.loader import load_adapter_class

            version_dir, manifest = installed
            loaded = load_adapter_class(version_dir, manifest)
            self._plugin_cache[provider_id] = loaded
            return loaded
        extension = self._extension_adapters().get(provider_id)
        if extension is not None:
            return extension
        raise ValueError(f"Unsupported LLM provider: {provider_id}")

    def invalidate(self, provider_id: str | None = None) -> None:
        """Invalidate the cache after plugin install/uninstall."""
        if provider_id is None:
            self._plugin_cache.clear()
        else:
            self._plugin_cache.pop(provider_id, None)


registry = ProviderRegistry()
