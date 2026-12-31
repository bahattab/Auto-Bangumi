"""Parsing and validation of the plugin manifest ``plugin.toml``.

Shared by the host loader and ``ab-plugin``, hence in the SDK: plugin authors can
validate without the host.
"""

import os
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import Literal

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel, Field, field_validator, model_validator

from . import SDK_VERSION

MANIFEST_NAME = "plugin.toml"
# Pure Python only (design doc 2.4): any file with these suffixes is rejected
NATIVE_SUFFIXES = (".so", ".pyd", ".dylib", ".dll")
# Tool-generated directories (venvs, caches, build output): not plugin code, skipped
# when scanning and packaging
TOOLING_DIRS = frozenset(
    {
        "__pycache__",
        ".git",
        ".venv",
        "dist",
        "node_modules",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
    }
)
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_ENTRY_RE = re.compile(r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")
# Legal custom element names (lowercase, hyphenated), prefixed ab-plugin- to avoid
# clashing with the host
_ELEMENT_RE = re.compile(r"^ab-plugin-[a-z0-9]+(?:-[a-z0-9]+)*$")

# Ids plugins cannot take: core is the registration identity of host builtins, and a
# plugin using it would share Provider ownership; local is the directory of local
# plugins under config/plugins/ and would clash with catalog installs at
# config/plugins/<id>/
CORE_PLUGIN_ID = "core"
RESERVED_IDS = frozenset({CORE_PLUGIN_ID, "local"})

# Frontend mount points (section 3.8)
UiSlot = Literal[
    "settings.section",
    "bangumi.detail.tab",
    "bangumi.card.action",
    "page",
    "dashboard.widget",
]


def owns_element(plugin_id: str, element: str) -> bool:
    """Whether element falls in the ``ab-plugin-<id>`` namespace."""
    prefix = f"ab-plugin-{plugin_id}"
    return element == prefix or element.startswith(prefix + "-")


class ManifestError(ValueError):
    pass


class PluginUi(BaseModel):
    """``[[plugin.ui]]``: where a custom element defined by an ES module under the
    plugin's ``web/`` mounts in the host."""

    slot: UiSlot
    element: str = Field(description="custom element name, must start with ab-plugin-")
    entry: str = Field(
        description=(
            "ES module defining the element, relative to the plugin root, under web/"
        )
    )
    title: dict[str, str] = Field(
        min_length=1,
        description="Title by language, e.g. {zh-CN = '…', en-US = '…'}",
    )

    @field_validator("element")
    @classmethod
    def _check_element(cls, value: str) -> str:
        if not _ELEMENT_RE.match(value):
            raise ValueError(
                "element must be a lowercase custom element name starting with "
                "ab-plugin-"
            )
        return value

    @field_validator("entry")
    @classmethod
    def _check_entry(cls, value: str) -> str:
        parts = PurePosixPath(value).parts
        if "\\" in value or len(parts) < 2 or parts[0] != "web" or ".." in parts:
            raise ValueError(
                "entry must be a relative path under web/, e.g. 'web/index.js'"
            )
        return value


class PluginManifest(BaseModel):
    id: str
    name: str
    version: str
    sdk: str = Field(description="required ab_sdk version range, e.g. '>=0.1,<1'")
    entry: str = Field(
        description="'package.module:PluginSubclass', relative to the plugin root"
    )
    description: str = ""
    authors: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    extension_points: list[str] = Field(
        default_factory=list,
        description=(
            "Extension points provided (for catalog display only; the host uses the "
            "actual registrations)"
        ),
    )
    default_enabled: bool = Field(
        default=True,
        description=(
            "Whether enabled by default when no switch is set; builtin plugins only"
        ),
    )
    ui: list[PluginUi] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not ID_RE.match(value):
            raise ValueError(
                "id may only contain lowercase letters, digits and hyphens"
            )
        if value in RESERVED_IDS:
            raise ValueError(f"id {value!r} is reserved by the host")
        return value

    @field_validator("version")
    @classmethod
    def _check_version(cls, value: str) -> str:
        try:
            Version(value)
        except InvalidVersion as e:
            raise ValueError(f"invalid version: {value}") from e
        return value

    @field_validator("sdk")
    @classmethod
    def _check_sdk(cls, value: str) -> str:
        try:
            SpecifierSet(value)
        except InvalidSpecifier as e:
            raise ValueError(f"invalid sdk version range: {value}") from e
        return value

    @field_validator("entry")
    @classmethod
    def _check_entry(cls, value: str) -> str:
        if not _ENTRY_RE.match(value):
            raise ValueError("entry must look like 'my_plugin:MyPlugin'")
        return value

    @model_validator(mode="after")
    def _check_ui_elements(self) -> PluginManifest:
        # custom element names are global: confined to the ab-plugin-<id> namespace,
        # so a plugin cannot take another's element names
        for ui in self.ui:
            if not owns_element(self.id, ui.element):
                raise ValueError(
                    f"element {ui.element!r} must be ab-plugin-{self.id} "
                    f"or start with ab-plugin-{self.id}-"
                )
        return self

    @property
    def entry_module(self) -> str:
        return self.entry.split(":", 1)[0]

    @property
    def entry_class(self) -> str:
        return self.entry.split(":", 1)[1]

    def sdk_compatible(self, sdk_version: str = SDK_VERSION) -> bool:
        # During 0.x prereleases match too, to ease development against beta SDKs
        return SpecifierSet(self.sdk).contains(sdk_version, prereleases=True)


def parse_manifest(text: str, source: str = MANIFEST_NAME) -> PluginManifest:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"{source}: TOML syntax error: {e}") from e
    table = data.get("plugin")
    if not isinstance(table, dict):
        raise ManifestError(f"{source}: missing [plugin] table")
    try:
        return PluginManifest.model_validate(table)
    except ValueError as e:
        raise ManifestError(f"{source}: {e}") from e


def load_manifest(plugin_dir: Path) -> PluginManifest:
    path = plugin_dir / MANIFEST_NAME
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise ManifestError(f"{path}: cannot read: {e}") from e
    return parse_manifest(text, str(path))


def native_files(plugin_dir: Path) -> list[Path]:
    """Native extension files in the plugin directory (relative paths)."""
    found = []
    for root, dirs, names in os.walk(plugin_dir):
        dirs[:] = sorted(d for d in dirs if d not in TOOLING_DIRS)
        found += [
            (Path(root) / n).relative_to(plugin_dir)
            for n in names
            if n.endswith(NATIVE_SUFFIXES)
        ]
    return sorted(found)


def check(plugin_dir: Path) -> tuple[PluginManifest | None, list[str]]:
    """Validate a plugin dir: manifest, SDK range, entry and frontend files, native
    extensions."""
    try:
        manifest = load_manifest(plugin_dir)
    except ManifestError as e:
        return None, [str(e)]
    problems = []
    if not manifest.sdk_compatible():
        problems.append(f"requires ab_sdk {manifest.sdk}, current SDK is {SDK_VERSION}")
    module = Path(*manifest.entry_module.split("."))
    if not any(
        (plugin_dir / candidate).is_file()
        for candidate in (module.with_suffix(".py"), module / "__init__.py")
    ):
        problems.append(f"entry module {manifest.entry_module} does not exist")
    problems.extend(
        f"frontend entry {ui.entry} does not exist"
        for ui in manifest.ui
        if not (plugin_dir / ui.entry).is_file()
    )
    problems += [
        f"contains native extension {p}; only pure Python is allowed"
        for p in native_files(plugin_dir)
    ]
    return manifest, problems
