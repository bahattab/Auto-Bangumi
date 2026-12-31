"""Entry point of the Windows executable (built by windows/AutoBangumi.spec).

It only prepares the environment the application expects (a writable working
directory, desktop defaults for the first run) and then starts ``main``. Every
value can be overridden with an environment variable of the same name.
"""

import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def data_dir() -> Path:
    """``AB_HOME`` if set, otherwise ``%LOCALAPPDATA%\\AutoBangumi``."""
    if home := os.getenv("AB_HOME"):
        return Path(home)
    base = os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "AutoBangumi"


def prepare() -> Path:
    """Enter the data directory and set the first-run defaults for a desktop PC."""
    home = data_dir()
    home.mkdir(parents=True, exist_ok=True)
    # config/ and data/ are resolved against the working directory on import
    os.chdir(home)
    # The Docker defaults (172.17.0.1, /downloads) mean nothing on Windows.
    # They are only read when config.json does not exist yet.
    for name, value in {
        "HOST": "127.0.0.1",
        "AB_DOWNLOADER_HOST": "127.0.0.1:8080",
        "AB_DOWNLOAD_PATH": str(Path.home() / "Downloads" / "Bangumi"),
        "AB_LANGUAGE": "en",
    }.items():
        os.environ.setdefault(name, value)
    return home


def is_up(url: str) -> bool:
    try:
        # Loopback only: never send this through a system proxy
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{url}/health", timeout=2) as response:
            return response.status == 200
    except OSError:
        return False


def open_when_ready(url: str) -> None:
    for _ in range(120):
        if is_up(url):
            webbrowser.open(url)
            return
        time.sleep(0.5)


def run() -> None:
    home = prepare()

    from module.conf import VERSION, settings

    url = f"http://127.0.0.1:{settings.program.webui_port}"
    browser = not os.getenv("AB_NO_BROWSER")
    if is_up(url):
        print(f"AutoBangumi is already running at {url}")
        if browser:
            webbrowser.open(url)
        return

    print(f"AutoBangumi {VERSION}\n  Web UI: {url}\n  Data:   {home}")
    print("  Close this window or press Ctrl+C to stop.\n")
    if browser:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()

    import main

    main.serve()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
    except Exception:
        import traceback

        traceback.print_exc()
        # A double-clicked console closes at once and would hide the error
        if sys.stdin and sys.stdin.isatty():
            input("AutoBangumi stopped. Press Enter to close this window.")
        sys.exit(1)
