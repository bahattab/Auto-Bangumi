"""Checker.check_downloader_detail -- construction errors must be caught too and not
break the startup loop.
"""

from unittest.mock import MagicMock, patch

from module.checker import Checker


async def test_construction_error_returns_false_not_raises():
    """An unknown downloader type makes DownloadClient() raise on construction; it must
    be caught as (False, 'unreachable'), or it breaks the _wait_for_downloader wait
    loop.
    """
    settings = MagicMock()
    settings.downloader.type = "bogus-type"
    with (
        patch("module.checker.checker.settings", settings),
        patch(
            "module.downloader.DownloadClient",
            side_effect=Exception("Unsupported downloader type: bogus-type"),
        ),
    ):
        ok, reason = await Checker.check_downloader_detail()

    assert ok is False
    assert reason == "unreachable"


async def test_mock_downloader_short_circuits_ok():
    settings = MagicMock()
    settings.downloader.type = "mock"
    with patch("module.checker.checker.settings", settings):
        ok, reason = await Checker.check_downloader_detail()
    assert ok is True
    assert reason is None
