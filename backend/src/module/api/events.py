"""SSE endpoint: pushes merged status/downloader/log updates, replacing the frontend's
three polling loops (hooks/useAppInfo.ts:24, pages/index/downloader.vue:28,
store/log.ts:25).

A single connection pushes status/downloader/log/update on its own tick cadence,
matching the original polling intervals; the frontend falls back to the old polling
logic if subscribing fails. These are "state snapshots" rather than events, so they
are still sampled on the cadence, but only changes are pushed:

- downloader: all connections share one 5s cache for querying the downloader; one
  frame is pushed when a connection is established, and afterwards only when the
  payload differs from the last one pushed on this connection.
- log: on connect, and after the log is rotated/truncated, the whole tail is pushed
  (``log``, or ``log_clear`` when the log is empty); otherwise only complete lines
  added since last time are pushed (``log_append``, always ending with a newline),
  and nothing is pushed if there are none.

notification (notification center unread count) is event-driven: each connection
subscribes to ``inbox.changed`` on the plugin event bus (published on notification
center writes/reads/deletes) and queries the database and pushes as soon as it
arrives, instead of comparing revision numbers on a cadence. One frame is pushed on
connect as the initial state.

Other events on the bus (published by the host and plugins) are forwarded as ``bus``
frames for plugin frontend components to subscribe to via
``host.events.on(kind, ...)``; a frame is ``{"kind": ..., "payload": {...}}``.
"""

import asyncio
import dataclasses
import json
import logging
import os
import time
from collections import deque
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from ab_sdk import Event
from module.api import log as log_api
from module.api.deps import get_context
from module.api.log import _read_log_tail
from module.conf import LOG_PATH, VERSION
from module.core import AppContext
from module.database import Database
from module.downloader import list_torrents
from module.notification.inbox import InboxChanged, inbox_revision
from module.plugin.bus import ALL_EVENTS
from module.plugin.host import get_bus
from module.security.api import get_current_user
from module.update.updater import get_update_progress

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/events", tags=["events"], dependencies=[Depends(get_current_user)]
)


# Tick cadence (seconds) and each event's push multiple of it, matching the original
# polling intervals one to one: status 3s, downloader 5s, log 10s.
_TICK_SECONDS = 1
_STATUS_EVERY = 3
_DOWNLOADER_EVERY = 5
_LOG_EVERY = 10

# Timeout limit for downloader queries (seconds). When the downloader is unreachable,
# qB/aria2 auth retries may block for 20-30s, and SSE pushes serially on a single
# connection: without a limit the status/log events would stall with it.
# The value must be well below the downloader's 5s push interval.
_DOWNLOADER_TIMEOUT_SECONDS = 3.0

# TTL (seconds) of the shared torrent list cache: all SSE connections together query
# at most once every 5s
_DOWNLOADER_CACHE_SECONDS = 5.0

# Maximum backlog of bus events awaiting forwarding per connection
_FORWARD_BACKLOG = 200


def _status_payload(ctx: AppContext) -> dict:
    """Build a status payload with the same structure as GET /program/status."""
    return {
        "status": ctx.is_running,
        "version": VERSION,
        "first_run": ctx.first_run,
    }


async def _downloader_payload() -> list[dict] | None:
    """Get the torrent list of all downloader instances; None if all instances are
    unreachable or time out.

    The timeout is per instance, so one unavailable instance does not affect the
    torrents of the others; on timeout asyncio.wait_for cancels the inner task and
    waits for it to exit, so slow queries do not leak. None is pushed to the frontend
    as null, as an explicit "downloader unavailable" signal.
    """
    return await list_torrents(timeout=_DOWNLOADER_TIMEOUT_SECONDS)


async def _notification_payload() -> dict:
    """Notification center unread count + latest message id (the frontend uses
    latest_id to tell new messages apart from read operations)."""
    async with Database() as db:
        return {
            "unread_count": await db.inbox.unread_count(),
            "latest_id": await db.inbox.latest_id(),
        }


class _TorrentCache:
    """Torrent list cache shared by all SSE connections (encoded as JSON).

    The lock ensures concurrent connections query the downloader only once at a time;
    the timestamp is taken when the query starts, so a connection fetching on the
    roughly 5s cadence does not get data that is one round old.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._fetched_at = -_DOWNLOADER_CACHE_SECONDS
        self._data: str | None = None

    async def get(self) -> str:
        async with self._lock:
            now = time.monotonic()
            if (
                self._data is None
                or now - self._fetched_at >= _DOWNLOADER_CACHE_SECONDS
            ):
                # Do not update the timestamp if the query is cancelled (the connection
                # holding the lock disconnected); the next connection queries again
                self._data = json.dumps(await _downloader_payload())
                self._fetched_at = now
            return self._data


_torrents = _TorrentCache()


class _LogCursor:
    """The log read position of one SSE connection.

    The whole tail ``log`` is pushed (``log_clear`` when empty) on the first frame and
    when the log was rotated (inode changed), truncated (size smaller than the offset
    read), had its mtime move back, or was cleared via /log/clear (clear count
    changed); otherwise only the complete lines added after the offset are pushed as
    ``log_append``. The increment is cut at the last newline: multibyte characters are
    never split, and every frame is whole lines the frontend can append directly.
    """

    def __init__(self) -> None:
        self._ino: int | None = None
        self._mtime_ns = 0
        self._offset = 0
        self._generation = -1

    def _read(self) -> dict | None:
        try:
            st = os.stat(LOG_PATH)
            generation = log_api._clear_generation
            if (
                generation == self._generation
                and st.st_ino == self._ino
                and st.st_size >= self._offset
                and st.st_mtime_ns >= self._mtime_ns
            ):
                self._mtime_ns = st.st_mtime_ns
                if st.st_size == self._offset:
                    return None
                with open(LOG_PATH, "rb") as f:
                    f.seek(self._offset)
                    data = f.read(st.st_size - self._offset)
                data = data[: data.rfind(b"\n") + 1]
                if not data:
                    return None
                self._offset += len(data)
                event = "log_append"
            else:
                data, offset = _read_log_tail()
                self._ino, self._mtime_ns, self._offset, self._generation = (
                    st.st_ino,
                    st.st_mtime_ns,
                    offset,
                    generation,
                )
                event = "log"
                if not data:
                    # EventSource does not dispatch events with empty data: push
                    # log_clear for an empty log, so that after another tab clears it,
                    # or on reconnect after clearing, no stale log remains
                    event, data = "log_clear", b"1"
        except FileNotFoundError:
            # Not created yet, or in the gap of a rotation rename: skip this round
            return None
        return {"event": event, "data": data.decode("utf-8", errors="replace")}

    async def frame(self) -> dict | None:
        return await asyncio.to_thread(self._read)


class _InboxWatch:
    """One SSE connection's subscription to the event bus: notification center changes
    and other events awaiting forwarding.

    The bus callback only sets ``wake``; ``pending`` means a frame is still owed to the
    frontend (the initial frame, or a retry after a failed query). The frame's
    ``revision`` is the revision at push time, consistent with the old polling.
    """

    def __init__(self) -> None:
        self.wake = asyncio.Event()
        self.pending = True
        self._inbox_changed = False
        # Drop the oldest when the frontend cannot keep up, so that a slow connection
        # does not pile up without bound
        self._forward: deque[dict] = deque(maxlen=_FORWARD_BACKLOG)
        bus = get_bus()
        self._unsubscribe = (
            bus.subscribe(ALL_EVENTS, self._on_event) if bus is not None else None
        )

    def _on_event(self, event: Event) -> None:
        if event.kind == InboxChanged.kind:
            self._inbox_changed = True
        else:
            payload = (
                dataclasses.asdict(event) if dataclasses.is_dataclass(event) else {}
            )
            self._forward.append(
                {
                    "event": "bus",
                    "data": json.dumps(
                        {"kind": event.kind, "payload": payload}, default=str
                    ),
                }
            )
        self.wake.set()

    def close(self) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None

    def forwarded(self) -> list[dict]:
        """Take the bus event frames awaiting forwarding."""
        frames = list(self._forward)
        self._forward.clear()
        return frames

    async def frame(self) -> dict | None:
        """Query the database and return an SSE frame if there is a pending change;
        return None if there is none or the query fails."""
        if self._inbox_changed:
            self._inbox_changed = False
            self.pending = True
        if not self.pending:
            return None
        rev = inbox_revision()
        try:
            payload = await _notification_payload()
        except Exception:
            logger.debug("SSE: notification payload unavailable", exc_info=True)
            return None
        self.pending = False
        payload["revision"] = rev
        return {"event": "notification", "data": json.dumps(payload)}

    async def wait(self, deadline: float) -> bool:
        """Wait until ``deadline`` (event loop time) or a bus event; return True if
        there was an event."""
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            return False
        try:
            await asyncio.wait_for(self.wake.wait(), remaining)
        except TimeoutError:
            return False
        self.wake.clear()
        return True


async def _event_generator(request: Request, ctx: AppContext):
    """Core loop pushing status/downloader/log events on their cadences and
    notification on demand."""
    loop = asyncio.get_running_loop()
    inbox = _InboxWatch()
    log = _LogCursor()
    tick = 0
    last_update: str | None = None
    last_downloader: str | None = None
    try:
        while True:
            if await request.is_disconnected():
                break

            # Update progress: pushed only while an update is running (phase != idle)
            # and the payload changed, to avoid flooding duplicate frames; checked
            # every tick so that download progress is timely enough.
            progress = get_update_progress()
            if progress.get("phase") != "idle":
                payload = json.dumps(progress)
                if payload != last_update:
                    last_update = payload
                    yield {"event": "update", "data": payload}

            if tick % _STATUS_EVERY == 0:
                yield {"event": "status", "data": json.dumps(_status_payload(ctx))}

            if tick % _DOWNLOADER_EVERY == 0:
                # Push null rather than skip when unavailable, so the frontend can
                # detect the degraded downloader (store/downloader.ts keeps old data
                # on null and does not crash).
                torrents = await _torrents.get()
                if torrents != last_downloader:
                    last_downloader = torrents
                    yield {"event": "downloader", "data": torrents}

            if tick % _LOG_EVERY == 0:
                log_frame = await log.frame()
                if log_frame is not None:
                    yield log_frame

            # Notification center: initial frame on connect, and retries after an
            # earlier failed query
            frame = await inbox.frame()
            if frame is not None:
                yield frame
            for frame in inbox.forwarded():
                yield frame

            # Wait for the next tick; push immediately if a bus event arrives meanwhile
            deadline = loop.time() + _TICK_SECONDS
            while await inbox.wait(deadline):
                frame = await inbox.frame()
                if frame is not None:
                    yield frame
                for frame in inbox.forwarded():
                    yield frame
            tick += 1
    finally:
        inbox.close()


@router.get("/stream", response_class=EventSourceResponse)
async def event_stream(
    request: Request, ctx: AppContext = Depends(get_context)
) -> AsyncIterator[ServerSentEvent]:
    """A single SSE connection pushing status/downloader/log events on their cadences,
    and notification events when the notification center changes."""
    # Frame data is already an encoded string (log is raw text); use raw_data to avoid
    # another round of JSON encoding
    async for frame in _event_generator(request, ctx):
        yield ServerSentEvent(event=frame["event"], raw_data=frame["data"])
