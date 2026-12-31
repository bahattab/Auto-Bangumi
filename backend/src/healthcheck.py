"""Docker HEALTHCHECK: probe /health; exit code 0 means healthy.

The port comes from config.json (changeable in the WebUI; AB_WEBUI_PORT is only written
on first start), so 7892 must not be hard-coded. Try IPv4 loopback first, then IPv6:
busybox wget resolves localhost to ::1 while we listen only on 0.0.0.0 by default
(#1106); with IPV6/HOST=::1 only ::1 is reachable. Standard library only, so the whole
app is not imported every 30 seconds.
"""

import json
import sys
import urllib.request
from pathlib import Path

CONFIG_PATH = Path("config/config.json")
DEFAULT_PORT = 7892


def webui_port(config_path: Path = CONFIG_PATH) -> int:
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        return int(config["program"]["webui_port"])
    except OSError, ValueError, KeyError, TypeError:
        return DEFAULT_PORT


def main() -> int:
    port = webui_port()
    # Ignore HTTP_PROXY etc.: the loopback probe must not go through a proxy
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for host in ("127.0.0.1", "[::1]"):
        try:
            with opener.open(f"http://{host}:{port}/health", timeout=2):
                return 0
        except OSError:
            continue
    return 1


if __name__ == "__main__":
    sys.exit(main())
