"""External text translation: service fallback, quotas, cache and the API guard."""

import json
from unittest.mock import patch

import httpx2
import pytest

from module import translate as translator
from module.conf import settings
from module.models.config import Translator

TITLE = "葬送のフリーレン"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(settings, "translator", Translator())
    translator.reset_cache()
    yield
    translator.reset_cache()


@pytest.fixture
def serve(monkeypatch):
    """Answer requests by host name and record which hosts were called."""
    calls: list[str] = []
    handlers: dict = {}

    def handle(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        return handlers[request.url.host](request)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))

    async def shared():
        return client

    monkeypatch.setattr(translator, "get_shared_client", shared)
    return handlers, calls


def _google(text):
    return lambda _: httpx2.Response(200, json=[[[text[:3], "x"], [text[3:], "y"]]])


def _mymemory(text):
    return lambda _: httpx2.Response(
        200, json={"responseData": {"translatedText": text}}
    )


GOOGLE, MYMEMORY = "translate.googleapis.com", "api.mymemory.translated.net"


async def test_google_segments_are_joined_and_cached(serve):
    handlers, calls = serve
    handlers[GOOGLE] = _google("فريرن")
    assert await translator.translate([TITLE], "ar") == ["فريرن"]
    assert await translator.translate([TITLE], "ar") == ["فريرن"]
    assert calls == [GOOGLE]


async def test_falls_back_and_pauses_the_failing_service(serve):
    handlers, calls = serve
    handlers[GOOGLE] = lambda _: httpx2.Response(429)
    handlers[MYMEMORY] = _mymemory("Frieren")
    assert await translator.translate([TITLE], "en") == ["Frieren"]
    assert await translator.translate(["鬼滅の刃"], "en") == ["Frieren"]
    assert calls == [GOOGLE, MYMEMORY, MYMEMORY]


async def test_html_answer_and_quota_warning_are_not_translations(serve):
    handlers, _ = serve
    handlers[GOOGLE] = lambda _: httpx2.Response(200, text="<html>sorry</html>")
    handlers[MYMEMORY] = _mymemory("MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE")
    assert await translator.translate([TITLE], "ar") == [None]


async def test_long_text_does_not_pause_mymemory(serve):
    handlers, _ = serve
    handlers[GOOGLE] = lambda _: httpx2.Response(429)
    handlers[MYMEMORY] = _mymemory("ok")
    assert await translator.translate(["長" * 400], "en") == [None]
    assert await translator.translate([TITLE], "en") == ["ok"]


async def test_own_server_is_the_only_one_used(serve):
    handlers, calls = serve
    settings.translator.base_url = "http://libre.local/"
    settings.translator.api_key = "k"
    seen = {}

    def answer(request):
        seen.update(json.loads(request.content), path=request.url.path)
        return httpx2.Response(500)

    handlers["libre.local"] = answer
    assert await translator.translate([TITLE], "ar") == [None]
    assert calls == ["libre.local"]
    assert (seen["path"], seen["api_key"]) == ("/translate", "k")


async def test_disabled_sends_nothing(serve):
    _, calls = serve
    settings.translator.enable = False
    assert await translator.translate([TITLE], "ar") == [None]
    assert calls == []


def test_api_requires_login(unauthed_client):
    response = unauthed_client.post(
        "/api/v1/translate", json={"texts": [TITLE], "target": "ar"}
    )
    assert response.status_code == 401


def test_api_validates_and_returns_translations(authed_client):
    async def fake(texts, target):
        return [f"{target}:{t}" for t in texts]

    with patch("module.api.translate.translate", fake):
        ok = authed_client.post(
            "/api/v1/translate", json={"texts": ["a"], "target": "ar"}
        )
        too_many = authed_client.post(
            "/api/v1/translate", json={"texts": ["a"] * 51, "target": "ar"}
        )
        bad_target = authed_client.post(
            "/api/v1/translate", json={"texts": ["a"], "target": "fr"}
        )
    assert ok.json() == {"translations": ["ar:a"]}
    assert (too_many.status_code, bad_target.status_code) == (422, 422)
