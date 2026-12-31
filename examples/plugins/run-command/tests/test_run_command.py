import asyncio
import json
import logging
import sys
import time

import pytest
from run_command import RunCommand

from ab_sdk.events import FileRenamed, OrganizedFile, TorrentOrganized
from ab_sdk.testing import create_plugin

ORGANIZED = TorrentOrganized(
    torrent_hash="abc",
    bangumi_id=None,
    files=(
        OrganizedFile("/dl/Show/Season 1/Show S01E01.mkv", "media"),
        OrganizedFile("/dl/Show/Season 1/Show S01E01.ass", "subtitle"),
    ),
)
RENAMED = FileRenamed(
    bangumi_id=7, old_path="/dl/a.mkv", new_path="/dl/b.mkv", file_kind="media"
)

# The child writes its arguments and AB_* environment variables to the file
# named by argv[1]
DUMP = (
    "import json, os, sys; "
    "json.dump({'argv': sys.argv[2:], "
    "'env': {k: v for k, v in os.environ.items() if k.startswith('AB_')}}, "
    "open(sys.argv[1], 'w'))"
)


def run(options: dict, event=ORGANIZED) -> None:
    plugin, _ = create_plugin(RunCommand, options)
    asyncio.run(plugin.on_event(event))


def test_on_event_organized_passes_env_and_placeholders_without_shell(
    tmp_path, monkeypatch
):
    # The host's own AB_* credentials are not passed to the command
    monkeypatch.setenv("AB_DOWNLOADER_PASSWORD", "s3cret")
    out = tmp_path / "out.json"
    command = [
        *(sys.executable, "-c", DUMP, str(out)),
        *("{torrent_hash}", "$HOME; {x}", "pre-{torrent_hash}", "{files}"),
    ]
    run({"command": command})
    got = json.loads(out.read_text())
    # $HOME and ; arrive literally: no shell involved; unknown and embedded
    # placeholders are kept as is; {files} expands to one argument per file
    assert got["argv"] == [
        "abc",
        "$HOME; {x}",
        "pre-{torrent_hash}",
        "/dl/Show/Season 1/Show S01E01.mkv",
        "/dl/Show/Season 1/Show S01E01.ass",
    ]
    assert got["env"] == {
        "AB_EVENT": "torrent.organized",
        "AB_BANGUMI_ID": "",
        "AB_DOWNLOADER_ID": "default",
        "AB_TORRENT_HASH": "abc",
        "AB_FILES": "/dl/Show/Season 1/Show S01E01.mkv\n"
        "/dl/Show/Season 1/Show S01E01.ass",
    }


def test_on_event_renamed_when_selected_passes_rename_fields(tmp_path):
    out = tmp_path / "out.json"
    command = [sys.executable, "-c", DUMP, str(out), "{old_path}"]
    run({"command": command, "events": ["file.renamed"]}, RENAMED)
    got = json.loads(out.read_text())
    assert got["argv"] == ["/dl/a.mkv"]
    assert got["env"]["AB_BANGUMI_ID"] == "7"
    assert got["env"]["AB_NEW_PATH"] == "/dl/b.mkv"
    assert got["env"]["AB_FILE_KIND"] == "media"


@pytest.mark.parametrize(
    ("options", "event"),
    [({"command": []}, ORGANIZED), ({}, RENAMED)],
)
def test_on_event_unwanted_runs_nothing(tmp_path, options, event):
    out = tmp_path / "out.json"
    options.setdefault("command", [sys.executable, "-c", DUMP, str(out)])
    run(options, event)
    assert not out.exists()


def test_on_event_timeout_kills_command(caplog):
    command = [sys.executable, "-c", "import time; time.sleep(30)"]
    plugin, _ = create_plugin(RunCommand, {"command": command, "timeout": 1})
    start = time.monotonic()
    with caplog.at_level(logging.WARNING):
        asyncio.run(plugin.on_event(ORGANIZED))
    assert time.monotonic() - start < 10
    assert "terminated" in caplog.text


def test_on_event_background_child_does_not_delay_success(caplog):
    # A background process inherited stderr; the command has exited, so there is
    # no waiting for the background process
    command = ["sh", "-c", "sleep 5 & exit 0"]
    plugin, _ = create_plugin(RunCommand, {"command": command, "timeout": 2})
    start = time.monotonic()
    with caplog.at_level(logging.INFO):
        asyncio.run(plugin.on_event(ORGANIZED))
    assert time.monotonic() - start < 2
    assert "finished" in caplog.text and "terminated" not in caplog.text


def test_on_event_files_placeholder_keeps_newline_in_path(tmp_path):
    # {files} uses the original path list: a path with a newline stays one argument
    # (AB_FILES can only join by line)
    out = tmp_path / "out.json"
    event = TorrentOrganized(
        torrent_hash="abc",
        bangumi_id=1,
        files=(OrganizedFile("/dl/a\nb.mkv", "media"),),
    )
    run({"command": [sys.executable, "-c", DUMP, str(out), "{files}"]}, event)
    assert json.loads(out.read_text())["argv"] == ["/dl/a\nb.mkv"]


def test_on_event_huge_stderr_keeps_only_tail(caplog):
    # Output far beyond the pipe buffer: discarded while reading, so the command
    # does not stall until the timeout and the log has only the last 2000 bytes
    script = (
        "import sys; sys.stderr.write('x' * 5_000_000 + 'END'); sys.stderr.flush(); "
        "sys.exit(3)"
    )
    start = time.monotonic()
    with caplog.at_level(logging.WARNING):
        run({"command": [sys.executable, "-c", script], "timeout": 10})
    assert time.monotonic() - start < 5
    [record] = caplog.records
    assert "exit code 3" in record.getMessage()
    assert record.args[-1] == "x" * 1997 + "END"


def test_on_event_nonzero_exit_logs_code_and_stderr(caplog):
    script = "import sys; sys.stderr.write('boom'); sys.exit(3)"
    with caplog.at_level(logging.WARNING):
        run({"command": [sys.executable, "-c", script]})
    assert "exit code 3" in caplog.text and "boom" in caplog.text


def test_on_event_missing_program_is_logged_not_raised(caplog):
    with caplog.at_level(logging.WARNING):
        run({"command": ["/nonexistent/ab-run-command-test"]})
    assert "Could not start command" in caplog.text
