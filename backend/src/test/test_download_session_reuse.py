"""Regression tests for qBittorrent session reuse (#1039 / #900).

The concrete client is cached across ``async with DownloadClient()`` blocks so
we log in once, re-authenticate only when the session expires, and rebuild when
connection settings change.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from module.downloader.client.qb_downloader import QbDownloader
from module.downloader.download_client import DownloadClient


def _patch_qb_settings(mock_settings, host="localhost:8080"):
    mock_settings.downloader.type = "qbittorrent"
    mock_settings.downloader.host = host
    mock_settings.downloader.username = "admin"
    mock_settings.downloader.password = "admin"
    mock_settings.downloader.ssl = False


class _FakeHTTP:
    """Minimal httpx2.AsyncClient stand-in counting logins and data requests."""

    def __init__(self, login_calls: list, request_calls: list):
        self._login_calls = login_calls
        self._request_calls = request_calls

    async def post(self, url, data=None):
        # auth/login and auth/logout both arrive via post(); count logins only.
        if url.endswith("auth/login"):
            self._login_calls.append(url)
        resp = MagicMock()
        resp.status_code = 200
        resp.text = "Ok."
        return resp

    async def request(self, method, url, **kwargs):
        self._request_calls.append((method, url))
        resp = MagicMock()
        resp.status_code = 200
        resp.text = "Ok."
        resp.json = list
        return resp

    async def aclose(self):
        pass


class TestSessionReuse:
    async def test_two_blocks_share_one_login(self):
        """Two sequential ``async with DownloadClient()`` blocks log in once."""
        login_calls: list = []
        request_calls: list = []

        def make_http(*args, **kwargs):
            return _FakeHTTP(login_calls, request_calls)

        with patch("module.downloader.download_client.settings") as mock_settings:
            _patch_qb_settings(mock_settings)
            with patch(
                "module.downloader.client.qb_downloader.httpx2.AsyncClient",
                side_effect=make_http,
            ):
                async with DownloadClient():
                    pass
                async with DownloadClient():
                    pass

        assert len(login_calls) == 1

    async def test_expired_session_reauths_once_and_retries(self):
        """A 403 mid-operation forces exactly one re-login, then the op succeeds."""
        qb = QbDownloader("localhost:8080", "admin", "admin", ssl=False)
        login_calls: list = []
        request_calls: list = []

        class _Fake403Once:
            async def post(self, url, data=None):
                login_calls.append(url)
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Ok."
                return resp

            async def request(self, method, url, **kwargs):
                request_calls.append((method, url))
                resp = MagicMock()
                # First data request hits an expired session; retry succeeds.
                resp.status_code = 403 if len(request_calls) == 1 else 200
                resp.json = list
                return resp

            async def aclose(self):
                pass

        with patch(
            "module.downloader.client.qb_downloader.httpx2.AsyncClient",
            return_value=_Fake403Once(),
        ):
            await qb.auth()
            resp = await qb._get("torrents/info")

        assert resp.status_code == 200
        assert len(login_calls) == 2  # initial login + one forced re-login
        assert len(request_calls) == 2  # original request + one retry

    async def test_settings_change_creates_new_client(self):
        """Changing the connection settings retires the cached client."""
        with patch("module.downloader.download_client.settings") as mock_settings:
            _patch_qb_settings(mock_settings, host="host-a:8080")
            first = DownloadClient().client
            reused = DownloadClient().client  # same settings -> same client
            _patch_qb_settings(mock_settings, host="host-b:8080")
            rebuilt = DownloadClient().client  # settings changed -> new client

        assert first is reused
        assert first is not rebuilt

    async def test_no_login_idempotency_on_cheap_reauth(self):
        """QbDownloader.auth() short-circuits when already authenticated."""
        qb = QbDownloader("localhost:8080", "admin", "admin", ssl=False)
        login_calls: list = []

        def make_http(*args, **kwargs):
            client = MagicMock()

            async def _post(url, data=None):
                login_calls.append(url)
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Ok."
                return resp

            client.post = _post
            client.aclose = AsyncMock()
            return client

        with patch(
            "module.downloader.client.qb_downloader.httpx2.AsyncClient",
            side_effect=make_http,
        ):
            assert await qb.auth() is True
            assert await qb.auth() is True  # cheap, no second login

        assert len(login_calls) == 1

    async def test_concurrent_auth_calls_share_one_login(self):
        """Concurrent auth() calls (overlapping loop ticks) must be single-flight: only
        one login POST, otherwise concurrent failed logins add up toward qB's WebUI IP
        ban threshold.
        """
        qb = QbDownloader("localhost:8080", "admin", "admin", ssl=False)
        login_calls: list = []

        class _SlowLogin:
            async def post(self, url, data=None):
                if url.endswith("auth/login"):
                    login_calls.append(url)
                    await asyncio.sleep(0.01)
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Ok."
                return resp

            async def aclose(self):
                pass

        with patch(
            "module.downloader.client.qb_downloader.httpx2.AsyncClient",
            return_value=_SlowLogin(),
        ):
            r1, r2 = await asyncio.gather(qb.auth(), qb.auth())

        assert r1 is True and r2 is True
        assert len(login_calls) == 1


class _FakeRejectHTTP:
    """An httpx2 stand-in whose login is always rejected (wrong password)."""

    def __init__(self, login_calls: list):
        self._login_calls = login_calls

    async def post(self, url, data=None):
        if url.endswith("auth/login"):
            self._login_calls.append(url)
        resp = MagicMock()
        resp.status_code = 200
        resp.text = "Fails."
        return resp

    async def aclose(self):
        pass


class TestCredentialFailureLatch:
    """After rejected credentials, do not retry login every tick: about 5 failures
    trigger qB's IP ban.
    """

    async def test_bad_credentials_do_not_relogin_every_block(self):
        login_calls: list = []

        with patch("module.downloader.download_client.settings") as mock_settings:
            _patch_qb_settings(mock_settings)
            with patch(
                "module.downloader.client.qb_downloader.httpx2.AsyncClient",
                side_effect=lambda *a, **k: _FakeRejectHTTP(login_calls),
            ):
                for _ in range(3):  # three loop ticks arriving one after another
                    with pytest.raises(ConnectionError):
                        async with DownloadClient():
                            pass

        assert len(login_calls) == 1

    async def test_concurrent_bad_credential_auths_send_one_login(self):
        """Concurrent waiters must not each send a login POST after the first failure
        has confirmed "credentials rejected".
        """
        login_calls: list = []

        class _SlowReject:
            async def post(self, url, data=None):
                if url.endswith("auth/login"):
                    login_calls.append(url)
                    await asyncio.sleep(0.01)
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Fails."
                return resp

            async def aclose(self):
                pass

        qb = QbDownloader("localhost:8080", "admin", "wrong", ssl=False)
        with patch(
            "module.downloader.client.qb_downloader.httpx2.AsyncClient",
            return_value=_SlowReject(),
        ):
            r = await asyncio.gather(qb.auth(), qb.auth(), qb.auth())

        assert r == [False, False, False]
        assert len(login_calls) == 1

    async def test_latch_cleared_on_explicit_clear(self):
        """Saving the config (reload_settings) clears the latch, allowing one more login
        attempt.
        """
        from module.downloader.download_client import clear_credential_latch

        login_calls: list = []

        with patch("module.downloader.download_client.settings") as mock_settings:
            _patch_qb_settings(mock_settings)
            with patch(
                "module.downloader.client.qb_downloader.httpx2.AsyncClient",
                side_effect=lambda *a, **k: _FakeRejectHTTP(login_calls),
            ):
                with pytest.raises(ConnectionError):
                    async with DownloadClient():
                        pass
                clear_credential_latch()
                with pytest.raises(ConnectionError):
                    async with DownloadClient():
                        pass

        assert len(login_calls) == 2


class TestRetiredClientLifecycle:
    async def test_two_rapid_settings_changes_close_both_retired_clients(self):
        """Changing settings twice in a row (with no enter in between) must not lose the
        first retired client — its connection pool must be closed on the next enter, not
        leak until the process ends.
        """
        fakes: list = []

        class _TrackedHTTP:
            def __init__(self):
                self.closed = False
                fakes.append(self)

            async def post(self, url, data=None):
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Ok."
                return resp

            async def aclose(self):
                self.closed = True

        with (
            patch("module.downloader.download_client.settings") as mock_settings,
            patch(
                "module.downloader.client.qb_downloader.httpx2.AsyncClient",
                side_effect=lambda *a, **k: _TrackedHTTP(),
            ),
        ):
            _patch_qb_settings(mock_settings, host="host-a:8080")
            async with DownloadClient():
                pass  # A is authenticated, pool open
            _patch_qb_settings(mock_settings, host="host-b:8080")
            DownloadClient()  # retires A (not entered)
            _patch_qb_settings(mock_settings, host="host-c:8080")
            DownloadClient()  # retires B -- must not displace and forget A
            async with DownloadClient():
                pass

        assert fakes[0].closed is True  # A's pool is closed, not leaked

    async def test_cancelled_auth_releases_holder_bookkeeping(self):
        """When auth() in __aenter__ is cancelled or raises, the refcount must be
        released, or a retired client stays in pending-close forever and its pool never
        closes.
        """
        from module.downloader import download_client as dc

        class _HangingLogin:
            async def post(self, url, data=None):
                if url.endswith("auth/login"):
                    await asyncio.Event().wait()  # blocks until cancelled
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Ok."
                return resp

            async def aclose(self):
                pass

        with patch("module.downloader.download_client.settings") as mock_settings:
            _patch_qb_settings(mock_settings)
            with patch(
                "module.downloader.client.qb_downloader.httpx2.AsyncClient",
                return_value=_HangingLogin(),
            ):

                async def enter_block():
                    async with DownloadClient():
                        pass

                task = asyncio.create_task(enter_block())
                await asyncio.sleep(0.01)  # wait to enter auth()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task

        assert dc._active_holders == {}

    async def test_settings_change_does_not_close_client_mid_login(self):
        """Settings change while another block is still inside auth() in __aenter__ (not
        yet refcounted) — the client it is logging in with must not be closed.
        """
        events: list[str] = []
        login_started = asyncio.Event()
        release_login = asyncio.Event()

        class _SlowLoginHTTP:
            async def post(self, url, data=None):
                if url.endswith("auth/login"):
                    login_started.set()
                    await release_login.wait()
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Ok."
                return resp

            async def aclose(self):
                events.append("A-closed")

        class _FastHTTP:
            async def post(self, url, data=None):
                resp = MagicMock()
                resp.status_code = 200
                resp.text = "Ok."
                return resp

            async def aclose(self):
                pass

        with (
            patch("module.downloader.download_client.settings") as mock_settings,
            patch(
                "module.downloader.client.qb_downloader.httpx2.AsyncClient",
                side_effect=[_SlowLoginHTTP(), _FastHTTP()],
            ),
        ):
            _patch_qb_settings(mock_settings, host="host-a:8080")

            async def block1():
                async with DownloadClient():
                    events.append("block1-in")
                events.append("block1-out")

            task = asyncio.create_task(block1())
            await login_started.wait()  # block1 is in the middle of auth()

            _patch_qb_settings(mock_settings, host="host-b:8080")
            async with DownloadClient():  # retires A and triggers the close decision
                pass

            release_login.set()
            await task

        assert "A-closed" in events
        # A may only close after block1 has entered (finalized by block1's __aexit__),
        # never in the middle of its login.
        assert events.index("A-closed") > events.index("block1-in")
