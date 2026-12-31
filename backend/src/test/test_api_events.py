"""Tests for the events SSE endpoint and its payload builders."""

import asyncio
import json
import os
import time
from itertools import chain, repeat
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from module.api import events, v1
from module.api.events import (
    _downloader_payload,
    _LogCursor,
    _status_payload,
    _TorrentCache,
)
from module.api.log import _clear_log_files

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def fresh_torrent_cache(monkeypatch):
    """The torrent list cache is module-level shared state (including a lock bound to an
    event loop), so give each test case a fresh one.
    """
    monkeypatch.setattr(events, "_torrents", _TorrentCache())


@pytest.fixture
def app():
    """Create a FastAPI app with v1 routes for testing."""
    app = FastAPI()
    app.include_router(v1, prefix="/api")
    return app


@pytest.fixture
def unauthed_client(app):
    """TestClient without auth (no override)."""
    return TestClient(app)


# ---------------------------------------------------------------------------
# Auth requirement — safe to hit synchronously: the dependency rejects the
# request with 401 before the (otherwise-infinite) generator ever starts.
# ---------------------------------------------------------------------------


class TestAuthRequired:
    @patch("module.security.api.DEV_AUTH_BYPASS", False)
    def test_stream_unauthorized(self, unauthed_client):
        """GET /events/stream without auth returns 401."""
        response = unauthed_client.get("/api/v1/events/stream")
        assert response.status_code == 401


# ---------------------------------------------------------------------------
# Payload builders — exercised directly (not through the infinite generator)
# ---------------------------------------------------------------------------


class TestStatusPayload:
    def test_status_payload_running(self):
        """_status_payload mirrors GET /program/status's running shape."""
        ctx = MagicMock()
        ctx.is_running = True
        ctx.first_run = False

        payload = _status_payload(ctx)

        assert payload["status"] is True
        assert payload["first_run"] is False
        assert "version" in payload

    def test_status_payload_stopped(self):
        """_status_payload reflects a stopped program."""
        ctx = MagicMock()
        ctx.is_running = False
        ctx.first_run = True

        payload = _status_payload(ctx)

        assert payload["status"] is False
        assert payload["first_run"] is True


class TestDownloaderPayload:
    async def test_downloader_payload_success(self):
        """_downloader_payload returns the torrent list on success."""
        torrents = [{"hash": "abc", "name": "Episode 1"}]
        mock_client = AsyncMock()
        mock_client.get_torrent_info = AsyncMock(return_value=torrents)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "module.downloader.download_client.DownloadClient", return_value=mock_client
        ):
            result = await _downloader_payload()

        assert result == [{**torrents[0], "downloader_id": "default"}]
        mock_client.get_torrent_info.assert_called_once_with(
            category="Bangumi", status_filter=None
        )

    async def test_downloader_payload_unavailable_returns_none(self):
        """_downloader_payload swallows client errors and returns None so the
        stream skips that tick instead of crashing the connection."""
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(side_effect=RuntimeError("no downloader"))
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "module.downloader.download_client.DownloadClient", return_value=mock_client
        ):
            result = await _downloader_payload()

        assert result is None


def _make_hung_client(cancelled: asyncio.Event) -> AsyncMock:
    """Build a DownloadClient mock whose torrent fetch hangs until cancelled,
    setting `cancelled` when the hung task is actually torn down."""

    async def hung_fetch(*args, **kwargs):
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return []

    mock_client = AsyncMock()
    mock_client.get_torrent_info = hung_fetch
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    return mock_client


class TestDownloaderPayloadTimeout:
    async def test_downloader_payload_hung_fetch_returns_none_and_cancels_task(self):
        """A downloader fetch exceeding the timeout returns None promptly and
        the hung task is cancelled rather than leaked."""
        cancelled = asyncio.Event()
        mock_client = _make_hung_client(cancelled)

        with (
            patch(
                "module.downloader.download_client.DownloadClient",
                return_value=mock_client,
            ),
            patch("module.api.events._DOWNLOADER_TIMEOUT_SECONDS", 0.05),
        ):
            start = time.monotonic()
            result = await _downloader_payload()
            elapsed = time.monotonic() - start

        assert result is None
        assert elapsed < 1.0
        assert cancelled.is_set()


class TestEventGeneratorNonBlocking:
    async def test_event_generator_hung_downloader_emits_status_and_null_downloader(
        self, tmp_path
    ):
        """With an unreachable downloader, the stream still yields the status
        event promptly and emits an explicit null downloader payload instead
        of stalling the whole connection."""
        from module.api.events import _event_generator

        request = AsyncMock()
        request.is_disconnected = AsyncMock(return_value=False)
        ctx = MagicMock()
        ctx.is_running = True
        ctx.first_run = False

        cancelled = asyncio.Event()
        mock_client = _make_hung_client(cancelled)

        with (
            patch(
                "module.downloader.download_client.DownloadClient",
                return_value=mock_client,
            ),
            patch("module.api.events._DOWNLOADER_TIMEOUT_SECONDS", 0.05),
            patch("module.api.events.LOG_PATH", tmp_path / "missing.log"),
        ):
            gen = _event_generator(request, ctx)
            try:
                # both status and downloader events must arrive within the timeout in
                # tick 1
                status_event = await asyncio.wait_for(gen.__anext__(), timeout=1.0)
                downloader_event = await asyncio.wait_for(gen.__anext__(), timeout=1.0)
            finally:
                await gen.aclose()

        assert status_event["event"] == "status"
        assert json.loads(status_event["data"])["status"] is True
        assert downloader_event["event"] == "downloader"
        assert json.loads(downloader_event["data"]) is None


class TestTorrentCache:
    async def test_concurrent_streams_share_one_fetch_per_ttl(self, monkeypatch):
        """N connections fetch the torrent list at once: the downloader is queried only
        once within the TTL, and once more after it expires.
        """
        fetch = AsyncMock(return_value=[{"hash": "abc"}])
        monkeypatch.setattr(events, "_downloader_payload", fetch)
        cache = _TorrentCache()

        results = await asyncio.gather(*(cache.get() for _ in range(10)))
        await cache.get()
        assert fetch.await_count == 1
        assert set(results) == {json.dumps([{"hash": "abc"}])}

        monkeypatch.setattr(events, "_DOWNLOADER_CACHE_SECONDS", 0)
        await cache.get()
        assert fetch.await_count == 2


class TestLogCursor:
    """log frames: the whole tail first; then only new complete lines; after
    rotation/truncation the whole tail is re-sent.
    """

    @pytest.fixture
    def log_file(self, tmp_path):
        """_read_log_tail reads the file through module.api.log's own LOG_PATH binding,
        so patch both places.
        """
        log_file = tmp_path / "app.log"
        with (
            patch("module.api.events.LOG_PATH", log_file),
            patch("module.api.log.LOG_PATH", log_file),
        ):
            yield log_file

    async def test_missing_file_yields_no_frame(self, log_file):
        assert await _LogCursor().frame() is None

    async def test_first_frame_is_full_tail(self, log_file):
        log_file.write_text("hello world\n")

        frame = await _LogCursor().frame()

        assert frame == {"event": "log", "data": "hello world\n"}

    @pytest.mark.parametrize(
        ("appended", "expected"),
        [
            ("second 第二行\n", "second 第二行\n"),
            # Hold a partial line until complete; the offset only advances to the last
            # newline
            ("second\nthi", "second\n"),
            ("", None),
            ("thi", None),
        ],
    )
    async def test_append_yields_only_new_complete_lines(
        self, log_file, appended, expected
    ):
        log_file.write_text("hello world\n")
        cursor = _LogCursor()
        await cursor.frame()

        with log_file.open("a") as f:
            f.write(appended)
        frame = await cursor.frame()

        if expected is None:
            assert frame is None
        else:
            assert frame == {"event": "log_append", "data": expected}

    async def test_partial_line_is_sent_once_completed(self, log_file):
        log_file.write_text("hello world\n")
        cursor = _LogCursor()
        await cursor.frame()

        with log_file.open("a") as f:
            f.write("thi")
        assert await cursor.frame() is None
        with log_file.open("a") as f:
            f.write("rd\n")

        assert await cursor.frame() == {"event": "log_append", "data": "third\n"}

    async def test_empty_log_on_connect_yields_log_clear(self, log_file):
        """Reconnect after clearing: an empty log pushes log_clear so the frontend drops
        the previous connection's old text.
        """
        log_file.write_text("")
        cursor = _LogCursor()

        assert await cursor.frame() == {"event": "log_clear", "data": "1"}
        assert await cursor.frame() is None

    @pytest.mark.parametrize("clear", ["truncate", "api"])
    async def test_cleared_log_yields_log_clear_then_appends(self, log_file, clear):
        """Truncated or cleared via /log/clear: push log_clear once, then new lines
        incrementally.
        """
        log_file.write_text("old line\n")
        cursor = _LogCursor()
        await cursor.frame()

        if clear == "truncate":
            log_file.write_text("")
        else:
            _clear_log_files()
        assert await cursor.frame() == {"event": "log_clear", "data": "1"}
        assert await cursor.frame() is None
        with log_file.open("a") as f:
            f.write("fresh\n")

        assert await cursor.frame() == {"event": "log_append", "data": "fresh\n"}

    async def test_clear_then_regrow_past_offset_sends_full_frame(self, log_file):
        """Cleared, then the log grew past the old offset before the next read: still
        push the whole tail rather than increments from the old offset.
        """
        log_file.write_text("old line\n")
        cursor = _LogCursor()
        await cursor.frame()

        _clear_log_files()
        with log_file.open("a") as f:
            f.write("fresh line after clear\n")

        assert await cursor.frame() == {
            "event": "log",
            "data": "fresh line after clear\n",
        }

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            ("truncate", "new\n"),
            # log.txt is nearly empty after rotation; the whole tail includes the .1
            # backup
            ("rotate", "old line one\nold line two\nnew\n"),
            # Same inode and size, but mtime went backwards (replaced and written back)
            ("mtime_reset", "NEW line one\nNEW line two\n"),
        ],
    )
    async def test_rotation_or_truncation_yields_full_frame(
        self, log_file, change, expected
    ):
        log_file.write_text("old line one\nold line two\n")
        cursor = _LogCursor()
        await cursor.frame()

        if change == "truncate":
            log_file.write_text("new\n")
        elif change == "rotate":
            log_file.rename(log_file.with_name(f"{log_file.name}.1"))
            log_file.write_text("new\n")
        else:
            st = log_file.stat()
            log_file.write_text("NEW line one\nNEW line two\n")
            os.utime(log_file, ns=(st.st_atime_ns, st.st_mtime_ns - 10**9))

        assert await cursor.frame() == {"event": "log", "data": expected}


# ---------------------------------------------------------------------------
# notification event (unread count push for the notification center)
# ---------------------------------------------------------------------------


class TestNotificationEvent:
    """notification frames are driven by inbox.changed on the event bus (P5); the wire
    format is unchanged.
    """

    @pytest.fixture
    def bus(self, monkeypatch):
        from module.plugin import host
        from module.plugin.bus import EventBus

        bus = EventBus()
        monkeypatch.setattr(host, "_bus", bus)
        return bus

    def _generator(self, tmp_path, *, tick=0.01, payload=None, downloader=None):
        from module.api.events import _event_generator

        request = AsyncMock()
        request.is_disconnected = AsyncMock(return_value=False)
        ctx = MagicMock()
        ctx.is_running = True
        ctx.first_run = False
        notification = payload or AsyncMock(
            return_value={"unread_count": 2, "latest_id": 9}
        )
        patches = (
            patch(
                "module.api.events._downloader_payload",
                new=downloader or AsyncMock(return_value=None),
            ),
            patch("module.api.events.LOG_PATH", tmp_path / "missing.log"),
            patch("module.api.events._notification_payload", new=notification),
            patch("module.api.events._TICK_SECONDS", tick),
        )
        return _event_generator(request, ctx), patches

    async def _collect(self, gen, n):
        return [await asyncio.wait_for(gen.__anext__(), timeout=1.0) for _ in range(n)]

    async def test_first_tick_emits_notification_frame(self, tmp_path, bus):
        from module.notification.inbox import inbox_revision

        gen, patches = self._generator(tmp_path)
        with patches[0], patches[1], patches[2], patches[3]:
            try:
                events = await self._collect(gen, 3)
            finally:
                await gen.aclose()

        assert [e["event"] for e in events] == ["status", "downloader", "notification"]
        # Wire format matches 3.x: the unread_count / latest_id / revision fields
        data = json.loads(events[2]["data"])
        assert data == {"unread_count": 2, "latest_id": 9, "revision": inbox_revision()}

    async def test_no_frame_without_inbox_change(self, tmp_path, bus):
        gen, patches = self._generator(tmp_path)
        with patches[0], patches[1], patches[2], patches[3]:
            try:
                await self._collect(gen, 3)  # tick 1
                # tick3 status, tick6 status (tick5 downloader payload unchanged, not
                # pushed)
                # -- there must be no further notification in between
                more = await self._collect(gen, 2)
            finally:
                await gen.aclose()

        assert [e["event"] for e in more] == ["status", "status"]

    @pytest.mark.parametrize(
        ("second", "expected"),
        [
            (
                [{"hash": "a"}],
                ["status", "downloader", "notification", "status", "status"],
            ),
            (
                [{"hash": "b"}],
                ["status", "downloader", "notification", "status", "downloader"],
            ),
        ],
    )
    async def test_downloader_frame_only_when_payload_changes(
        self, tmp_path, bus, monkeypatch, second, expected
    ):
        fetch = AsyncMock(side_effect=chain([[{"hash": "a"}]], repeat(second)))
        monkeypatch.setattr(events, "_DOWNLOADER_CACHE_SECONDS", 0)
        gen, patches = self._generator(tmp_path, downloader=fetch)
        with patches[0], patches[1], patches[2], patches[3]:
            try:
                got = await self._collect(gen, 5)  # tick0 … tick5
            finally:
                await gen.aclose()

        assert [e["event"] for e in got] == expected
        assert fetch.await_count == 2

    async def test_inbox_change_pushes_frame_immediately(self, tmp_path, bus):
        from module.notification.inbox import bump_inbox_revision, inbox_revision

        # tick is 30s: without event push the next frame cannot arrive within 1s
        gen, patches = self._generator(tmp_path, tick=30)
        with patches[0], patches[1], patches[2], patches[3]:
            try:
                await self._collect(gen, 3)  # tick 1
                bump_inbox_revision()
                [frame] = await self._collect(gen, 1)
            finally:
                await gen.aclose()

        assert frame["event"] == "notification"
        assert json.loads(frame["data"])["revision"] == inbox_revision()

    async def test_bus_event_is_forwarded_as_bus_frame(self, tmp_path, bus):
        from dataclasses import dataclass
        from typing import ClassVar

        from ab_sdk import Event

        @dataclass(frozen=True, slots=True)
        class Picked(Event):
            kind: ClassVar[str] = "demo.picked"
            torrent_id: int

        gen, patches = self._generator(tmp_path, tick=30)
        with patches[0], patches[1], patches[2], patches[3]:
            try:
                await self._collect(gen, 3)  # tick 1
                bus.publish(Picked(torrent_id=7))
                [frame] = await self._collect(gen, 1)
            finally:
                await gen.aclose()

        assert frame["event"] == "bus"
        assert json.loads(frame["data"]) == {
            "kind": "demo.picked",
            "payload": {"torrent_id": 7},
        }

    async def test_unsubscribes_when_stream_closes(self, tmp_path, bus):
        gen, patches = self._generator(tmp_path)
        with patches[0], patches[1], patches[2], patches[3]:
            await self._collect(gen, 3)
            assert len(bus._subscribers) == 1
            await gen.aclose()
        assert bus._subscribers == []

    async def test_failed_query_is_retried_next_tick(self, tmp_path, bus):
        payload = AsyncMock(
            side_effect=[RuntimeError("db busy"), {"unread_count": 1, "latest_id": 3}]
        )
        gen, patches = self._generator(tmp_path, payload=payload)
        with patches[0], patches[1], patches[2], patches[3]:
            try:
                events = await self._collect(gen, 3)
            finally:
                await gen.aclose()

        # tick0: status + downloader (notification DB query fails); tick1 retry succeeds
        assert [e["event"] for e in events] == ["status", "downloader", "notification"]
        assert json.loads(events[2]["data"])["latest_id"] == 3
        assert payload.await_count == 2

    async def test_without_bus_only_initial_frame(self, tmp_path, monkeypatch):
        from module.plugin import host

        monkeypatch.setattr(host, "_bus", None)
        gen, patches = self._generator(tmp_path)
        with patches[0], patches[1], patches[2], patches[3]:
            try:
                events = await self._collect(gen, 5)
            finally:
                await gen.aclose()

        assert [e["event"] for e in events].count("notification") == 1
