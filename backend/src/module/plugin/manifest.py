"""Manifest parsing/validation lives in ``ab_sdk.manifest`` (shared with ``ab-plugin``);
re-exported here."""

from ab_sdk.manifest import (
    MANIFEST_NAME,
    ManifestError,
    PluginManifest,
    PluginUi,
    UiSlot,
    load_manifest,
    native_files,
    owns_element,
    parse_manifest,
)

__all__ = [
    "MANIFEST_NAME",
    "ManifestError",
    "PluginManifest",
    "PluginUi",
    "UiSlot",
    "load_manifest",
    "native_files",
    "owns_element",
    "parse_manifest",
]
