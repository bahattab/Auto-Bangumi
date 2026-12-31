"""``ab-plugin`` command line: ``new`` / ``validate`` / ``pack`` / ``dev``.

Depends only on ``ab_sdk``, so plugin authors need not install the host.
"""

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path
from string import Template

from . import SDK_VERSION, points
from .manifest import ID_RE, MANIFEST_NAME, TOOLING_DIRS, PluginManifest, check

# Directory names and files excluded from the package: dev artifacts, tests and
# author-side project files
_PACK_EXCLUDE_DIRS = TOOLING_DIRS | {
    "tests",
    "web-src",
}  # web-src is frontend source; only the built web/ is used at runtime
_PACK_EXCLUDE_FILES = frozenset({".DS_Store", "pyproject.toml", "uv.lock"})
_ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)  # fixed timestamp: same content, same sha256

KINDS = ("rename", "notifier", "search")
POINTS = {
    "rename": points.RENAME_STRATEGY,
    "notifier": points.NOTIFIER,
    "search": points.SEARCH_SITE,
}

# --------------------------------------------------------------------- Scaffolding

_MANIFEST = Template("""\
[plugin]
id = "$id"
name = "$name"
version = "0.1.0"
sdk = ">=$sdk_floor,<1"
entry = "$pkg:$cls"
description = ""
authors = []
extension_points = ["$point"]
""")

_PYPROJECT = Template("""\
# For local development and testing only; not packaged (ab-plugin pack excludes it)
[project]
name = "ab-plugin-$id"
version = "0.1.0"
requires-python = ">=3.14"
dependencies = ["autobangumi-sdk"]

[dependency-groups]
dev = ["pytest>=8.0.0"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
""")

_CODE = {
    "rename": Template('''\
"""$name: rename method $id."""

from ab_sdk import Plugin, points, provider
from ab_sdk.rename import RenameInput, RenameStrategy, pad


class Strategy:
    def target_name(self, f: RenameInput) -> str:
        return f"{f.title} S{pad(f.season)}E{pad(f.episode)}{f.suffix}"


class $cls(Plugin):
    @provider(points.RENAME_STRATEGY, id="$id")
    def strategy(self) -> RenameStrategy:
        return Strategy()
'''),
    "notifier": Template('''\
"""$name: notification channel $id."""

from ab_sdk import Plugin, points, provider
from ab_sdk.notify import NotificationMessage, NotifierFactory, NotifierSettings


class Channel:
    def __init__(self, settings: NotifierSettings) -> None:
        self.settings = settings

    async def send(self, message: NotificationMessage) -> bool:
        # Deliver message to your service here; return True on success
        return True

    async def test(self) -> tuple[bool, str]:
        ok = await self.send(
            NotificationMessage(
                kind="event", title="AutoBangumi", body="Notification test"
            )
        )
        return ok, "ok" if ok else "send failed"


class $cls(Plugin):
    @provider(points.NOTIFIER, id="$id")
    def channel(self) -> NotifierFactory:
        return Channel
'''),
    "search": Template('''\
"""$name: search site $id."""

from ab_sdk import Plugin, points, provider
from ab_sdk.search import SearchSite


class $cls(Plugin):
    @provider(points.SEARCH_SITE, id="$id")
    def site(self) -> SearchSite:
        # %s is replaced with the keywords
        return SearchSite(url="https://example.org/rss?q=%s", parser="tmdb")
'''),
}

_TEST = {
    "rename": Template("""\
from ab_sdk.testing import RenameStrategyContract, create_plugin
from $pkg import $cls


class TestStrategy(RenameStrategyContract):
    def create(self):
        plugin, _ = create_plugin($cls)
        return plugin.strategy()
"""),
    "notifier": Template("""\
from ab_sdk.notify import NotifierSettings
from ab_sdk.testing import NotifierContract, create_plugin
from $pkg import $cls


class TestChannel(NotifierContract):
    def create(self):
        plugin, _ = create_plugin($cls)
        return plugin.channel()(NotifierSettings())
"""),
    "search": Template("""\
from ab_sdk.testing import SearchSiteContract, create_plugin
from $pkg import $cls


class TestSite(SearchSiteContract):
    def create(self):
        plugin, _ = create_plugin($cls)
        return plugin.site()
"""),
}

_README = Template("""\
# $name

AutoBangumi plugin.

```bash
uv run ab-plugin validate .   # check manifest and SDK version
uv run pytest                 # contract tests
uv run ab-plugin dev .        # link into config/plugins/local/ and enable hot reload
uv run ab-plugin pack .       # package as dist/$id-<version>.zip
```
""")


def scaffold(target: Path, plugin_id: str, kind: str) -> list[Path]:
    """Create a plugin skeleton under ``target``; returns the created files."""
    pkg = plugin_id.replace("-", "_")
    parts = {
        "point": POINTS[kind],
        "id": plugin_id,
        "name": plugin_id,
        "pkg": pkg,
        "cls": "".join(p.capitalize() for p in plugin_id.split("-")) + "Plugin",
        "sdk_floor": ".".join(SDK_VERSION.split(".")[:2]),
    }
    files = {
        MANIFEST_NAME: _MANIFEST,
        "pyproject.toml": _PYPROJECT,
        "README.md": _README,
        f"{pkg}/__init__.py": _CODE[kind],
        "tests/test_contract.py": _TEST[kind],
    }
    created = []
    for rel, template in files.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template.substitute(parts), encoding="utf-8")
        created.append(path)
    return created


# --------------------------------------------------------------------- Validation


def _report(plugin_dir: Path) -> PluginManifest | None:
    manifest, problems = check(plugin_dir)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    return None if problems else manifest


# --------------------------------------------------------------------- Packaging


def pack(plugin_dir: Path, out_dir: Path, manifest: PluginManifest) -> Path:
    """Build the zip: content at the zip root (the signed catalog layout), with fixed
    order and timestamps."""
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{manifest.id}-{manifest.version}.zip"
    entries = []
    for root, dirs, names in os.walk(plugin_dir):
        dirs[:] = sorted(d for d in dirs if d not in _PACK_EXCLUDE_DIRS)
        for name in names:
            if name in _PACK_EXCLUDE_FILES or name.endswith(".pyc"):
                continue
            path = Path(root) / name
            entries.append((path.relative_to(plugin_dir).as_posix(), path))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for arcname, path in sorted(entries):
            info = zipfile.ZipInfo(arcname, _ZIP_EPOCH)
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())
    return target


# --------------------------------------------------------------------- dev


def _config_file(config_dir: Path) -> Path:
    # Dev hosts read config_dev.json, releases config.json (module.conf.config)
    for name in ("config_dev.json", "config.json"):
        if (config_dir / name).is_file():
            return config_dir / name
    raise FileNotFoundError(f"no config file in {config_dir}; start AutoBangumi once")


def link_dev(plugin_dir: Path, config_dir: Path, manifest: PluginManifest) -> Path:
    """Symlink into ``<config>/plugins/local/<id>`` and enable dev_mode,
    allow_unsigned and the plugin."""
    config_path = _config_file(config_dir)
    link = config_dir / "plugins" / "local" / manifest.id
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        if not (link.is_symlink() and link.resolve() == plugin_dir):
            raise FileExistsError(f"{link} exists and does not point to {plugin_dir}")
    else:
        link.symlink_to(plugin_dir, target_is_directory=True)

    config = json.loads(config_path.read_text(encoding="utf-8"))
    plugins = config.setdefault("plugins", {})
    plugins["dev_mode"] = True
    plugins["allow_unsigned"] = True
    plugins.setdefault("enabled", {})[manifest.id] = True
    tmp = config_path.with_name(config_path.name + ".tmp")
    tmp.write_text(json.dumps(config, indent=4, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, config_path)
    return link


# --------------------------------------------------------------------- Entry point


def _cmd_new(args: argparse.Namespace) -> int:
    if not ID_RE.match(args.id):
        print(
            "error: id may only contain lowercase letters, digits and hyphens",
            file=sys.stderr,
        )
        return 1
    target = Path(args.dir) / args.id
    if target.exists():
        print(f"error: {target} already exists", file=sys.stderr)
        return 1
    scaffold(target, args.id, args.kind)
    print(f"created {target}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    manifest = _report(Path(args.path).resolve())
    if manifest is None:
        return 1
    print(f"{manifest.id} {manifest.version}: OK (SDK {SDK_VERSION})")
    return 0


def _cmd_pack(args: argparse.Namespace) -> int:
    plugin_dir = Path(args.path).resolve()
    manifest = _report(plugin_dir)
    if manifest is None:
        return 1
    print(pack(plugin_dir, Path(args.out), manifest))
    return 0


def _cmd_dev(args: argparse.Namespace) -> int:
    plugin_dir = Path(args.path).resolve()
    manifest = _report(plugin_dir)
    if manifest is None:
        return 1
    try:
        link = link_dev(plugin_dir, Path(args.config_dir), manifest)
    except OSError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"{link} -> {plugin_dir}")
    print(
        "plugins.dev_mode enabled: after restarting AutoBangumi, changes in this "
        "directory reload the plugin automatically."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ab-plugin", description="AutoBangumi plugin tool"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    new = sub.add_parser("new", help="create a plugin skeleton")
    new.add_argument("id", help="plugin id (lowercase letters, digits, hyphens)")
    new.add_argument("--kind", choices=KINDS, default="rename", help="skeleton type")
    new.add_argument(
        "--dir", default=".", help="create under this directory (default: current)"
    )
    new.set_defaults(func=_cmd_new)

    validate = sub.add_parser("validate", help="check manifest and SDK version range")
    validate.add_argument("path", nargs="?", default=".")
    validate.set_defaults(func=_cmd_validate)

    pack_cmd = sub.add_parser("pack", help="package as an installable zip")
    pack_cmd.add_argument("path", nargs="?", default=".")
    pack_cmd.add_argument("-o", "--out", default="dist")
    pack_cmd.set_defaults(func=_cmd_pack)

    dev = sub.add_parser(
        "dev", help="link into config/plugins/local/ and enable hot reload"
    )
    dev.add_argument("path", nargs="?", default=".")
    dev.add_argument("--config-dir", default="config")
    dev.set_defaults(func=_cmd_dev)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
