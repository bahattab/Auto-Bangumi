"""End-to-end download test: AutoBangumi.exe with a real qBittorrent.

Usage: python windows/test_download.py <AutoBangumi.exe> <qbittorrent.exe>

A local HTTP server publishes an RSS feed, a .torrent file and, as its web seed,
the "episode" (random bytes). The test passes when AutoBangumi has read the feed,
qBittorrent has downloaded the file and AutoBangumi has renamed it for the media
library. Nothing leaves this computer; no tracker, DHT or real release is used.
"""

import base64
import hashlib
import http.cookiejar
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

RELEASE = "[AB-Test] Autobangumi Smoke Test - 01 [1080p].mkv"
EXPECTED = Path("Autobangumi Smoke Test/Season 1/Autobangumi Smoke Test S01E01.mkv")
EPISODE = os.urandom(3 * 1024 * 1024 + 123)
QB_PORT, AB_PORT, QB_PASSWORD = 8080, 7892, "qb-test-password"
AB = f"http://127.0.0.1:{AB_PORT}"
PIECE = 256 * 1024

jar = http.cookiejar.CookieJar()
# ProxyHandler({}): loopback requests must not go through a system proxy
opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar)
)


def bencode(value) -> bytes:
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, str):
        value = value.encode()
    if isinstance(value, bytes):
        return b"%d:%s" % (len(value), value)
    return b"d" + b"".join(bencode(k) + bencode(value[k]) for k in sorted(value)) + b"e"


def torrent(base: str) -> bytes:
    pieces = b"".join(
        hashlib.sha1(EPISODE[i : i + PIECE]).digest()
        for i in range(0, len(EPISODE), PIECE)
    )
    info = {
        "length": len(EPISODE),
        "name": RELEASE,
        "piece length": PIECE,
        "pieces": pieces,
    }
    return bencode({"info": info, "url-list": f"{base}/seed/"})


class Site(http.server.BaseHTTPRequestHandler):
    seeded = 0

    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        status, headers = 200, {}
        if self.path == "/rss":
            body = (
                "<?xml version='1.0'?><rss version='2.0'><channel><title>AB test</title>"
                f"<item><title>{RELEASE}</title><link>{base}/1</link>"
                f"<enclosure type='application/x-bittorrent' length='1' "
                f"url='{base}/1.torrent'/></item></channel></rss>"
            ).encode()
        elif self.path == "/1.torrent":
            body = torrent(base)
        elif urllib.parse.unquote(self.path) == f"/seed/{RELEASE}":
            body = EPISODE
            if requested := self.headers.get("Range"):
                start, _, end = requested.removeprefix("bytes=").partition("-")
                stop = int(end) + 1 if end else len(EPISODE)
                body, status = EPISODE[int(start) : stop], 206
                headers["Content-Range"] = f"bytes {start}-{stop - 1}/{len(EPISODE)}"
            Site.seeded += len(body)
        else:
            body, status = b"", 404
        self.send_response(status)
        for name, value in {**headers, "Content-Length": str(len(body))}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def call(method: str, path: str, data=None, form: bool = False):
    headers, body = {}, None
    if form:
        body = urllib.parse.urlencode(data).encode()
    elif data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(AB + path, body, headers, method=method)
    with opener.open(request, timeout=60) as response:
        return json.loads(response.read() or b"null")


def wait(what: str, check, seconds: int = 120):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if result := check():
                print(f"OK: {what}", flush=True)
                return result
        except OSError:
            pass
        time.sleep(1)
    raise SystemExit(f"FAILED: {what} (after {seconds} s)")


def require_free_port(port: int) -> None:
    """Another running copy would answer in place of the one under test."""
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            raise SystemExit(f"FAILED: port {port} is already in use")


def stop(process: subprocess.Popen) -> None:
    if os.name == "nt":
        # A one-file executable runs the program in a child process
        command = ["taskkill", "/F", "/T", "/PID", str(process.pid)]
        subprocess.run(command, check=False, capture_output=True)
    else:
        process.kill()
    process.wait()


def write_qb_profile(profile: Path) -> None:
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha512", QB_PASSWORD.encode(), salt, 100_000, 64)
    secret = ":".join(base64.b64encode(part).decode() for part in (salt, key))
    config = profile / "qBittorrent" / "config"
    config.mkdir(parents=True)
    lines = [
        "[LegalNotice]",
        "Accepted=true",
        "[BitTorrent]",
        "Session\\DHTEnabled=false",
        "Session\\LSDEnabled=false",
        "Session\\PeXEnabled=false",
        "[Network]",
        "PortForwardingEnabled=false",
        "[Preferences]",
        "WebUI\\Enabled=true",
        "WebUI\\Address=127.0.0.1",
        f"WebUI\\Port={QB_PORT}",
        "WebUI\\Username=admin",
        f'WebUI\\Password_PBKDF2="@ByteArray({secret})"',
    ]
    text = "\n".join(lines) + "\n"
    for name in ("qBittorrent.ini", "qBittorrent.conf"):  # Windows, Linux
        (config / name).write_text(text)


def scenario(library: Path, feed: str) -> None:
    wait("qBittorrent is up", lambda: opener.open(f"http://127.0.0.1:{QB_PORT}/"))
    wait("AutoBangumi is up", lambda: call("GET", "/health")["db_ok"])

    downloader = {"username": "admin", "password": QB_PASSWORD}
    host = f"127.0.0.1:{QB_PORT}"
    tested = call(
        "POST",
        "/api/v1/setup/test-downloader",
        {"type": "qbittorrent", "host": host, "ssl": False, **downloader},
    )
    if not tested["success"]:
        raise SystemExit(f"FAILED: wizard downloader test: {tested}")
    print(f"OK: wizard downloader test: {tested['message_en']}")
    account = {"username": "admin", "password": "ab-test-password"}
    call(
        "POST",
        "/api/v1/setup/complete",
        {
            **account,
            "downloader_type": "qbittorrent",
            "downloader_host": host,
            "downloader_username": downloader["username"],
            "downloader_password": downloader["password"],
            "downloader_path": str(library),
        },
    )
    call("POST", "/api/v1/auth/login", account, form=True)
    rss = {"name": "AB test", "url": feed, "aggregate": True, "parser": "parser"}
    print("Add feed:", call("POST", "/api/v1/rss/add", rss)["msg_en"])
    print("Refresh:", call("POST", "/api/v1/rss/refresh/all")["msg_en"])

    def downloaded():
        torrents = call("GET", "/api/v1/downloader/torrents")
        return any(t.get("progress") == 1 for t in torrents)

    wait("qBittorrent downloaded the torrent", downloaded)
    target = library / EXPECTED
    try:
        # The rename loop runs every 60 seconds
        wait(f"renamed to {EXPECTED}", target.is_file, 180)
    finally:
        print("Library:", [str(p.relative_to(library)) for p in library.rglob("*")])
    if target.read_bytes() != EPISODE:
        raise SystemExit("FAILED: the downloaded file differs from the original")
    print(f"OK: content is identical ({Site.seeded} bytes served)")


def main() -> None:
    autobangumi, qbittorrent = (str(Path(arg).resolve()) for arg in sys.argv[1:3])
    for port in (QB_PORT, AB_PORT):
        require_free_port(port)
    site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    # ignore_cleanup_errors: Windows releases the files of a killed process late
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp).resolve()
        home, profile, library = root / "ab", root / "qb", root / "Anime Library"
        home.mkdir()
        write_qb_profile(profile)
        env = {**os.environ, "AB_HOME": str(home), "AB_NO_BROWSER": "1"}
        log = home / "console.log"
        with log.open("wb") as out:
            processes = [
                subprocess.Popen([qbittorrent, f"--profile={profile}"]),
                subprocess.Popen([autobangumi], env=env, stdout=out, stderr=out),
            ]
            try:
                scenario(library, f"http://127.0.0.1:{site.server_port}/rss")
            except BaseException:
                print(log.read_text("utf-8", "replace")[-6000:])
                raise
            finally:
                for process in processes:
                    stop(process)


if __name__ == "__main__":
    main()
