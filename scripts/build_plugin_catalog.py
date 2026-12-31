"""Generate and sign the plugin catalog (the release assets of the ``plugins`` tag).

Usage (needs the update signing private key, see the release notes in CLAUDE.md)::

    uv run --no-project --with cryptography python scripts/build_plugin_catalog.py \
        --key ~/.autobangumi/update-signing-key.pem \
        --out release-assets  dist/*.zip

The inputs are zips built by ``ab-plugin pack``; ``--sources`` is the ``sources.json``
written by ``plugin_registry.py build`` (repo, commit and README of each plugin). The
output directory holds ``catalog.json``, every zip and their ``.sig`` files (ed25519
signature over the whole file, base64 text); upload them all to the GitHub release
``plugins``. For install-side verification see
``backend/src/module/plugin/installer.py``.
"""

import argparse
import base64
import hashlib
import json
import shutil
import tomllib
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

CATALOG_SCHEMA = 2
# In semver 4.0.0-beta.N < 4.0.0; writing 4.0.0 would shut out all 4.0 beta hosts
DEFAULT_MIN_AB = "4.0.0-beta.1"


def _entry(archive: Path, min_ab: str, sources: dict[str, dict[str, str]]) -> dict:
    with zipfile.ZipFile(archive) as zf:
        plugin = tomllib.loads(zf.read("plugin.toml").decode("utf-8"))["plugin"]
    source = sources.get(plugin["id"], {})
    return {
        "id": plugin["id"],
        "name": plugin["name"],
        "version": plugin["version"],
        "kind": "plugin",
        "extension_points": plugin.get("extension_points", []),
        "sdk": plugin["sdk"],
        "min_ab_version": min_ab,
        "description": plugin.get("description", ""),
        "authors": plugin.get("authors", []),
        "permissions": plugin.get("permissions", []),
        "has_web": bool(plugin.get("ui")),
        "repo": source.get("repo", ""),
        "commit": source.get("commit", ""),
        "path": source.get("path", "."),
        "readme": source.get("readme", ""),
        "asset": archive.name,
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
    }


def _sign(key: Ed25519PrivateKey, path: Path) -> None:
    signature = key.sign(path.read_bytes())
    Path(str(path) + ".sig").write_text(base64.b64encode(signature).decode() + "\n")


def build(
    archives: list[Path],
    out: Path,
    key_path: Path,
    min_ab: str = DEFAULT_MIN_AB,
    sources: dict[str, dict[str, str]] | None = None,
) -> Path:
    key = load_pem_private_key(key_path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("The signing key must be ed25519")
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for archive in sorted(archives):
        entries.append(_entry(archive, min_ab, sources or {}))
        shutil.copy2(archive, out / archive.name)
        _sign(key, out / archive.name)
    catalog = out / "catalog.json"
    catalog.write_text(
        json.dumps({"schema": CATALOG_SCHEMA, "plugins": entries}, indent=2) + "\n",
        encoding="utf-8",
    )
    _sign(key, catalog)
    return catalog


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("archives", nargs="*", type=Path)  # empty when all are delisted
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--min-ab", default=DEFAULT_MIN_AB)
    parser.add_argument("--sources", type=Path)
    args = parser.parse_args()
    sources = json.loads(args.sources.read_text("utf-8")) if args.sources else None
    print(build(args.archives, args.out, args.key, args.min_ab, sources))
