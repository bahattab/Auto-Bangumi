"""3.3 → 4.0 config migration (design doc section 9).

Only fields that have a home in 4.0 are migrated:

- ``downloader`` → the downloader instance with id ``default`` in
  ``plugins.instances``,
  ``plugins.slots.downloader = "default"``
- ``bangumi_manage.rename_method`` → ``plugins.slots.rename_strategy``
  (the deprecated ``normal`` becomes ``none``)
- ``bangumi_manage.revision_conflict_policy`` → ``plugins.slots.conflict_policy``
- Old notification field aliases: Bark ``token`` → ``device_key``, WeCom ``chat_id``
  → ``webhook_url`` (channel implementations no longer read the old fields)

Runs before ``Settings`` reads or writes the config file. The original is backed up
as ``<filename>.v3.bak`` before rewriting; on failure it is restored (leaving no
backup) and :class:`ConfigMigrationError` is raised, refusing to start.
This module must not import ``module.conf``: it is called before ``settings`` exists.
"""

import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from module.models.config import DEFAULT_DOWNLOADER_ID, DOWNLOADER_POINT, Config

logger = logging.getLogger(__name__)

_SLOT_FIELDS = {
    "rename_method": "rename_strategy",
    "revision_conflict_policy": "conflict_policy",
}


# Channel type → (old field, new field); 3.x channels read ``new or old``
_PROVIDER_ALIASES = {
    "bark": ("token", "device_key"),
    "wecom": ("chat_id", "webhook_url"),
}


class ConfigMigrationError(RuntimeError):
    """Config migration failed; the config file was restored from backup."""


def _section(config: dict[str, Any], key: str) -> dict[str, Any]:
    value = config.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigMigrationError(f"config migration failed at {key}: not an object")
    return value


def migrate_v3_dict(config: dict[str, Any]) -> list[str]:
    """Move 3.3 fields to their 4.0 places in place; returns the moved fields (empty
    list means nothing to migrate).

    Downloader fields merge into the existing ``default`` instance, created if absent;
    fields not present stay unchanged.
    """
    return _migrate_plugin_fields(config) + _migrate_provider_aliases(config)


def _migrate_provider_aliases(config: dict[str, Any]) -> list[str]:
    moved = []
    providers = _section(config, "notification").get("providers")
    for i, provider in enumerate(providers if isinstance(providers, list) else []):
        if not isinstance(provider, dict):
            continue
        old, new = _PROVIDER_ALIASES.get(
            str(provider.get("type", "")).lower(), ("", "")
        )
        # Settings.save() always writes old fields back as null; only ones with a
        # value are 3.3 leftovers
        if provider.get(old):
            legacy = provider.pop(old)
            provider[new] = provider.get(new) or legacy
            moved.append(f"notification.providers[{i}].{old}")
    return moved


def _migrate_plugin_fields(config: dict[str, Any]) -> list[str]:
    downloader = _section(config, "downloader")
    bangumi_manage = _section(config, "bangumi_manage")
    moved = [f"bangumi_manage.{key}" for key in _SLOT_FIELDS if key in bangumi_manage]
    if "downloader" in config:
        moved.insert(0, "downloader")
    if not moved:
        return moved

    plugins = config.setdefault("plugins", {})
    slots = plugins.setdefault("slots", {})
    if "downloader" in config:
        config.pop("downloader")
        options = dict(downloader)
        instances = plugins.setdefault("instances", [])
        instance: dict[str, Any] | None = next(
            (i for i in instances if i.get("id") == DEFAULT_DOWNLOADER_ID), None
        )
        if instance is None:
            instance = {
                "id": DEFAULT_DOWNLOADER_ID,
                "point": DOWNLOADER_POINT,
                "provider": "qbittorrent",
                "options": {},
            }
            instances.append(instance)
        instance["provider"] = options.pop("type", instance["provider"])
        instance["options"].update(options)
        slots["downloader"] = DEFAULT_DOWNLOADER_ID
    for old, slot in _SLOT_FIELDS.items():
        if old in bangumi_manage:
            slots[slot] = bangumi_manage.pop(old)
    if slots.get("rename_strategy") == "normal":
        slots["rename_strategy"] = "none"
    return moved


def _failed_field(error: Exception) -> str:
    if isinstance(error, ValidationError):
        first = error.errors(include_url=False)[0]
        loc = ".".join(str(p) for p in first["loc"])
        return f"{loc}: {first['msg']}"
    return str(error)


def migrate_v3_config(path: Path) -> bool:
    """Migrate the config file at ``path``; returns whether it was rewritten. A no-op
    for files already in 4.0 format."""
    config = json.loads(path.read_text(encoding="utf-8"))
    moved = migrate_v3_dict(config)
    if not moved:
        return False
    # Existing backups are not overwritten (downgrading to 3.3 then upgrading again,
    # only the first backup has the real downloader credentials); use .v3.bak.1,
    # .v3.bak.2 ...
    backup = path.with_name(path.name + ".v3.bak")
    n = 0
    while backup.exists():
        n += 1
        backup = path.with_name(f"{path.name}.v3.bak.{n}")
    shutil.copy2(path, backup)
    try:
        Config.model_validate(config)
        # Write a temp file then replace: a crash never leaves a half config file
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(config, indent=4, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(tmp, path)
    except Exception as e:
        # Move back rather than copy: the backup equals the original, and keeping it
        # would add one per failed restart
        os.replace(backup, path)
        message = (
            f"config migration to 4.0 failed at {_failed_field(e)}; "
            f"{path.name} was left unchanged. Fix the field and restart. "
            f"配置迁移失败，{path.name} 未改动，请修正该字段后重新启动。"
        )
        logger.critical(message)
        raise ConfigMigrationError(message) from e
    logger.info(
        "Migrated %s to 4.0 (%s); the 3.3 file is kept as %s",
        path.name,
        ", ".join(moved),
        backup.name,
    )
    return True
