"""Windows launcher: data directory and first-run defaults."""

import os
from pathlib import Path

import windows_app


def test_prepare_uses_local_app_data_and_keeps_user_values(tmp_path, monkeypatch):
    # chdir / setenv through monkeypatch first, so that both are restored
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AB_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("AB_DOWNLOADER_HOST", "nas:8080")
    for name in ("HOST", "AB_DOWNLOAD_PATH", "AB_LANGUAGE"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)

    home = windows_app.prepare()

    assert home == tmp_path / "Local" / "AutoBangumi"
    assert Path.cwd() == home
    assert os.environ["HOST"] == "127.0.0.1"
    assert os.environ["AB_DOWNLOADER_HOST"] == "nas:8080"
    assert os.environ["AB_DOWNLOAD_PATH"].endswith("Bangumi")


def test_ab_home_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("AB_HOME", str(tmp_path))
    assert windows_app.data_dir() == tmp_path
