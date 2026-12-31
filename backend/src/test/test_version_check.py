"""version_check: records the running version and refuses direct upgrades from before
3.3.
"""

import importlib
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

vc = importlib.import_module("module.update.version_check")


def _make_db(path, *tables: str) -> None:
    with closing(sqlite3.connect(path)) as conn:
        for table in tables:
            conn.execute(f"CREATE TABLE {table} (id INTEGER)")


@pytest.fixture
def paths(tmp_path, monkeypatch):
    version_path = tmp_path / "version_v4.info"
    legacy_path = tmp_path / "data.json"
    db_path = tmp_path / "data.db"
    _make_db(db_path, "bangumi", "rssitem")
    monkeypatch.setattr(vc, "VERSION_PATH", version_path)
    monkeypatch.setattr(vc, "V3_VERSION_PATH", tmp_path / "version.info")
    monkeypatch.setattr(vc, "LEGACY_DATA_PATH", legacy_path)
    monkeypatch.setattr(vc, "DATABASE_PATH", db_path)
    monkeypatch.setattr(vc, "VERSION", "4.0.0")
    # the release version's config file (config_dev.json in the test environment)
    monkeypatch.setattr(vc, "CONFIG_PATH", Path("config/config.json"))
    return version_path, legacy_path


def test_missing_version_file_records_current(paths):
    version_path, _ = paths
    assert vc.version_check() is None
    assert version_path.read_text() == "4.0.0\n"


def test_missing_version_file_with_30_database_is_refused(paths, tmp_path, monkeypatch):
    """3.0.x writes no version.info and its database lacks the rssitem table introduced
    in 3.1.
    """
    version_path, _ = paths
    db_path = tmp_path / "v30.db"
    _make_db(db_path, "bangumi", "torrent", "user")
    monkeypatch.setattr(vc, "DATABASE_PATH", db_path)
    # only 3.1.x reruns the 3.0 → 3.1 data migration when version.info is missing
    with pytest.raises(vc.UnsupportedUpgradeError, match=r"3\.0.*3\.1\.x"):
        vc.version_check()
    assert not version_path.exists()


def test_upgrade_from_33_keeps_v3_record_and_backs_up_database(paths, tmp_path):
    """3.3 compares only the minor of the last line of version.info: writing 4.x would
    be read as 3.0 and rebuild the database.
    """
    version_path, _ = paths
    v3_path = tmp_path / "version.info"
    v3_path.write_text("3.2.7\n3.3.6\n")
    last = vc.version_check()
    assert str(last) == "3.3.6"
    assert v3_path.read_text() == "3.2.7\n3.3.6\n"
    assert version_path.read_text() == "4.0.0\n"
    with closing(sqlite3.connect(tmp_path / "data.db.v3.bak")) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert tables == {"bangumi", "rssitem"}


def test_upgrade_from_33_prerelease_is_allowed(paths, tmp_path):
    (tmp_path / "version.info").write_text("3.3.0-beta.2\n")
    assert str(vc.version_check()) == "3.3.0-beta.2"


def _set_schema(path, version: int) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE schema_version (id INTEGER, version INTEGER)")
        conn.execute("INSERT INTO schema_version VALUES (1, ?)", (version,))
        conn.commit()


def test_later_4x_boot_makes_no_database_backup(paths, tmp_path):
    version_path, _ = paths
    _set_schema(tmp_path / "data.db", 28)
    (tmp_path / "version.info").write_text("3.3.6\n")
    version_path.write_text("4.0.0-beta.1\n")
    assert str(vc.version_check()) == "4.0.0-beta.1"
    assert version_path.read_text() == "4.0.0-beta.1\n4.0.0\n"
    assert not (tmp_path / "data.db.v3.bak").exists()


@pytest.mark.parametrize("record_4x", [True, False])
def test_upgrade_after_rollback_replaces_stale_database_backup(
    paths, tmp_path, record_4x
):
    """Upgrading again after rolling back to 3.3 and restoring the 3.x database: the old
    backup lacks changes made in 3.3 after the rollback.
    """
    version_path, _ = paths
    _set_schema(tmp_path / "data.db", 24)
    (tmp_path / "version.info").write_text("3.3.6\n")
    if record_4x:
        version_path.write_text("4.0.0\n")
    backup = tmp_path / "data.db.v3.bak"
    _make_db(backup, "stale")
    vc.version_check()
    with closing(sqlite3.connect(backup)) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert tables == {"bangumi", "rssitem", "schema_version"}
    assert not (tmp_path / "data.db.v3.bak.tmp").exists()


def test_backup_ignores_torn_temp_file_from_crashed_backup(paths, tmp_path):
    (tmp_path / "version.info").write_text("3.3.6\n")
    (tmp_path / "data.db.v3.bak.tmp").write_bytes(b"torn")
    vc.version_check()
    with closing(sqlite3.connect(tmp_path / "data.db.v3.bak")) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert tables == {"bangumi", "rssitem"}


def test_empty_schema_version_table_is_not_backed_up(paths, tmp_path):
    """Migration failing after 4.x created the DB: the tables exist but the version row
    is not written; this is not a 3.3 database.
    """
    version_path, _ = paths
    with closing(sqlite3.connect(tmp_path / "data.db")) as conn:
        conn.execute("CREATE TABLE schema_version (id INTEGER, version INTEGER)")
    version_path.write_text("4.0.0\n")
    vc.version_check()
    assert not (tmp_path / "data.db.v3.bak").exists()


def test_same_version_is_not_duplicated(paths):
    version_path, _ = paths
    version_path.write_text("4.0.0\n")
    vc.version_check()
    assert version_path.read_text() == "4.0.0\n"


def test_downgrade_is_not_recorded(paths):
    version_path, _ = paths
    version_path.write_text("4.1.0\n")
    vc.version_check()
    assert version_path.read_text() == "4.1.0\n"


@pytest.mark.parametrize("previous", ["3.2.7", "3.1.0", "2.6.4"])
def test_upgrade_from_pre_33_is_refused(paths, tmp_path, previous):
    version_path, _ = paths
    v3_path = tmp_path / "version.info"
    v3_path.write_text(previous + "\n")
    with pytest.raises(vc.UnsupportedUpgradeError, match=previous) as exc:
        vc.version_check()
    # this start already rewrote config.json in 4.0 format; advise restoring the backup
    # before going back to the old version
    assert "config.json.v3.bak" in str(exc.value)
    # do not rewrite the record on refusal, so rolling back to 3.3.x still migrates
    # normally
    assert v3_path.read_text() == previous + "\n"
    assert not version_path.exists()


def test_legacy_data_json_is_refused(paths):
    _, legacy_path = paths
    legacy_path.write_text("{}")
    with pytest.raises(vc.UnsupportedUpgradeError, match=r"2\.x"):
        vc.refuse_legacy_data()


def test_malformed_version_file_is_rewritten(paths):
    version_path, _ = paths
    version_path.write_text("garbage\n")
    assert vc.version_check() is None
    assert version_path.read_text() == "4.0.0\n"


@pytest.mark.parametrize("dev_version", ["DEV_VERSION", "local"])
def test_dev_builds_skip_the_gate(paths, monkeypatch, dev_version):
    version_path, _ = paths
    monkeypatch.setattr(vc, "VERSION", dev_version)
    version_path.write_text("3.1.0\n")
    assert vc.version_check() is None
