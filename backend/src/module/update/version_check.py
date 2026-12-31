import logging
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import semver

from module.conf import (
    DATA_PATH,
    LEGACY_DATA_PATH,
    V3_VERSION_PATH,
    VERSION,
    VERSION_PATH,
)
from module.conf.config import CONFIG_PATH

logger = logging.getLogger(__name__)

DATABASE_PATH = Path(DATA_PATH.removeprefix("sqlite:///"))

# 4.0 only upgrades from 3.3.x; cross-version migration code for older ones was removed.
MIN_UPGRADE_FROM = (3, 3)
# Schema version of 3.3.x
V3_SCHEMA_VERSION = 24


class UnsupportedUpgradeError(RuntimeError):
    """Existing data is from too old a version to upgrade directly to this one."""


def _upgrade_hint(previous: str, via: str = "3.3.x") -> str:
    # Before refusing, Settings has rewritten config.json to 4.0 format, unreadable by
    # old versions, so restore the pre-migration backup first
    backup = f"{CONFIG_PATH}.v3.bak"
    return (
        f"Detected data from AutoBangumi {previous}. Upgrading directly to "
        f"{VERSION} is not supported. If {backup} exists, copy it back to "
        f"{CONFIG_PATH} first. Then upgrade to the latest {via}, "
        "start it once so it migrates your data, then upgrade again. "
        f"检测到 {previous} 版本的数据，无法直接升级到 {VERSION}："
        f"若存在 {backup}，请先用它覆盖 {CONFIG_PATH}；"
        f"再升级到最新的 {via} 并启动一次完成数据迁移，然后再升级。"
    )


def refuse_legacy_data() -> None:
    """Raise :class:`UnsupportedUpgradeError` if a 2.x ``data.json`` remains.

    Also checked on first start (no database yet): otherwise a new database would be
    created as a fresh install, and only later starts would refuse.
    """
    if LEGACY_DATA_PATH.exists():
        raise UnsupportedUpgradeError(_upgrade_hint("2.x"))


def _is_v30_database() -> bool:
    """3.0.x writes no version.info, and its DB lacks the rssitem table added in 3.1."""
    with closing(sqlite3.connect(DATABASE_PATH)) as conn:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'rssitem'"
        ).fetchone()
    return row is None


def _read_last_version() -> semver.Version | None:
    try:
        lines = VERSION_PATH.read_text().splitlines()
        return semver.Version.parse(lines[-1].strip())
    except (IndexError, ValueError) as e:
        logger.warning(
            f"{VERSION_PATH} is empty or malformed ({e}); "
            "rewriting with the current version."
        )
        VERSION_PATH.write_text(VERSION + "\n")
        return None


def _read_v3_version() -> semver.Version | None:
    """3.x records are read, never written: 3.3 must still see its own version after
    rolling back."""
    try:
        lines = V3_VERSION_PATH.read_text().splitlines()
        return semver.Version.parse(lines[-1].strip())
    except (IndexError, ValueError) as e:
        logger.warning(f"{V3_VERSION_PATH} is empty or malformed ({e}).")
        return None


def _is_v3_schema(conn: sqlite3.Connection) -> bool:
    """The database still has the 3.x structure (4.0 migrations start at v25)."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_version'"
    ).fetchone():
        return True
    row = conn.execute("SELECT version FROM schema_version WHERE id = 1").fetchone()
    # 3.3 always writes a version row; an empty table is only a failed migration after
    # 4.x created the DB
    return row is not None and row[0] <= V3_SCHEMA_VERSION


def _backup_v3_database() -> None:
    """Back up a 3.x-structured database, for restoring when rolling back to 3.3.

    Upgrading again after rolling back re-backs up: the current DB holds everything in
    the old backup, so it replaces it. Only one is kept, so a restart loop from failed
    migrations does not pile up backups.
    """
    backup = DATABASE_PATH.with_name(DATABASE_PATH.name + ".v3.bak")
    tmp = backup.with_name(backup.name + ".tmp")
    with closing(sqlite3.connect(DATABASE_PATH)) as src:
        if not _is_v3_schema(src):
            return
        # A half file left by a crashed backup would make backup() fail
        tmp.unlink(missing_ok=True)
        # Use the SQLite backup API, not a file copy: unmerged WAL data must be
        # included
        with closing(sqlite3.connect(tmp)) as dst:
            src.backup(dst)
    # Replace after writing: a crash never destroys the old backup
    os.replace(tmp, backup)
    logger.info(f"Backed up the 3.x database to {backup}.")


def version_check() -> semver.Version | None:
    """Validate and record the version; returns the previous one (None if unknown).

    Only called when a database exists. Raises :class:`UnsupportedUpgradeError` and
    aborts startup if the previous version is below ``MIN_UPGRADE_FROM`` or the
    database is from 3.0.x.
    """
    if VERSION in ("DEV_VERSION", "local"):
        return None
    if VERSION_PATH.exists():
        # Upgrading again after rolling back to 3.3 and restoring the 3.x DB lands
        # here too
        _backup_v3_database()
        last_ver = _read_last_version()
        if last_ver is None:
            return None
    elif V3_VERSION_PATH.exists():
        last_ver = _read_v3_version()
        if last_ver is not None and (last_ver.major, last_ver.minor) < (
            MIN_UPGRADE_FROM
        ):
            raise UnsupportedUpgradeError(_upgrade_hint(str(last_ver)))
        _backup_v3_database()
        VERSION_PATH.write_text(VERSION + "\n")
        return last_ver
    else:
        # 3.3 does not run the 3.0 → 3.1 data migration either (skipped without
        # version.info); only 3.1.x will
        if _is_v30_database():
            raise UnsupportedUpgradeError(_upgrade_hint("3.0", via="3.1.x"))
        VERSION_PATH.write_text(VERSION + "\n")
        return None
    if semver.Version.parse(VERSION) > last_ver:
        with VERSION_PATH.open("a") as f:
            f.write(VERSION + "\n")
    return last_ver
