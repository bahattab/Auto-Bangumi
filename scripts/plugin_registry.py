"""Index tool for the plugin marketplace: ``plugins/registry/<id>.toml`` → validate,
test, package, collect.

The code stays in the author's own repository, pinned by full SHA (tags can move)::

    repo = "owner/name"
    commit = "<40-char SHA>"
    path = "."            # optional, the plugin's subdirectory in the repository
    sha256 = "<64 chars>" # of the zip built by the PR check; only these bytes are signed

When ``sha256`` is empty the PR check reports the value to fill in. The zip rebuilt after
merge must match it to be signed, so a build that yields different bytes in the PR and
after merge fails the release instead of signing unreviewed content.

Run from the repository root (the backend virtualenv has ab_sdk)::

    uv run --project backend python scripts/plugin_registry.py <command> ...

- ``check``: runs on PRs (read-only, no secrets), using the base branch's copy of this
  script. Handles only the entries this PR changes, runs the authors' tests and writes a
  review summary (Markdown) to stdout; exits 1 if any entry fails.
- ``plan``: after merge, lists the entries to rebuild (the rest reuse the published
  zip). Runs no author code.
- ``build-one``: packages one entry in a separate job (runs the author's frontend
  build, with no secrets).
- ``collect``: runs in the signing job and runs no author code. It downloads reused zips
  itself and checks them against the old catalog's sha256; newly built zips have their id
  and source verified one by one before going to ``build_plugin_catalog.py`` for signing.
  So even a tampered plugin build can only affect that plugin's own zip.
"""

import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from packaging.version import Version

from ab_sdk.cli import _PACK_EXCLUDE_DIRS, pack
from ab_sdk.manifest import ID_RE, MANIFEST_NAME, RESERVED_IDS, PluginManifest, check

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "plugins" / "registry"
BUILTIN_ROOT = ROOT / "backend" / "src" / "module" / "plugins" / "builtin"
PLUGIN_UI = ROOT / "webui" / "packages" / "plugin-ui"
PLUGIN_PUBKEY = ROOT / "backend" / "src" / "module" / "plugin" / "ab_plugin_pubkey.pem"
RELEASE_BASE = "https://github.com/EstrellaXD/Auto_Bangumi/releases/download/plugins"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
README_LIMIT = 16 * 1024
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_FIELDS = {"repo", "commit", "path", "sha256"}


class Reject(Exception):
    """The entry is rejected; the message goes into the review summary."""


@dataclass(frozen=True)
class Entry:
    id: str
    repo: str
    commit: str
    path: str = "."
    sha256: str = ""

    @classmethod
    def parse(cls, plugin_id: str, text: str) -> "Entry":
        if not ID_RE.match(plugin_id) or plugin_id in RESERVED_IDS:
            raise Reject(f"File name {plugin_id}.toml is not a valid plugin id")
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            raise Reject(f"Invalid TOML: {e}") from None
        if unknown := set(data) - _FIELDS:
            raise Reject(f"Unknown fields: {', '.join(sorted(unknown))}")
        if missing := {"repo", "commit"} - set(data):
            raise Reject(f"Missing fields: {', '.join(sorted(missing))}")
        entry = cls(
            plugin_id,
            str(data["repo"]),
            str(data["commit"]),
            str(data.get("path", ".")),
            str(data.get("sha256", "")),
        )
        if not REPO_RE.match(entry.repo):
            raise Reject("repo must be a GitHub owner/name")
        if not SHA_RE.match(entry.commit):
            raise Reject("commit must be a full 40-character SHA")
        path = PurePosixPath(entry.path)
        if path.is_absolute() or ".." in path.parts:
            raise Reject("path must be a relative path inside the repository")
        if entry.sha256 and not DIGEST_RE.match(entry.sha256):
            raise Reject("sha256 must be 64 lowercase hex characters")
        return entry

    @property
    def source(self) -> dict[str, str]:
        return {"repo": self.repo, "commit": self.commit, "path": self.path}


def registry_entries() -> list[Entry]:
    paths = sorted(REGISTRY.glob("*.toml"))
    if links := [p.name for p in paths if p.is_symlink()]:
        # A symlink could point the entry at an unchecked file outside registry
        raise Reject(f"Entries must not be symlinks: {', '.join(links)}")
    return [Entry.parse(p.stem, p.read_text("utf-8")) for p in paths]


def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def _tail(proc: subprocess.CompletedProcess[str], lines: int = 15) -> str:
    return "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-lines:])


def fetch(entry: Entry, workdir: Path) -> Path:
    """Shallow-fetch the pinned commit and return the plugin dir. Runs no repo code."""
    workdir.mkdir(parents=True, exist_ok=True)
    for cmd in (
        ["git", "init", "-q"],
        [
            "git",
            "fetch",
            "-q",
            "--depth",
            "1",
            f"https://github.com/{entry.repo}.git",
            entry.commit,
        ],
        ["git", "checkout", "-q", "FETCH_HEAD"],
    ):
        proc = _run(cmd, workdir)
        if proc.returncode != 0:
            raise Reject(
                f"Cannot fetch {entry.repo}@{entry.commit[:7]}: {_tail(proc, 3)}"
            )
    src = workdir / entry.path
    if not src.resolve().is_relative_to(workdir.resolve()):
        raise Reject("path points outside the repository via a symlink")
    if not (src / MANIFEST_NAME).is_file():
        raise Reject(
            f"No {MANIFEST_NAME} in {entry.path} of {entry.repo}@{entry.commit[:7]}"
        )
    return src


def build_web(src: Path) -> None:
    """With web-src/, discard the committed web/ and rebuild from source with pnpm."""
    web_src = src / "web-src"
    if not (web_src / "package.json").is_file():
        if (src / "web").exists():
            raise Reject(
                "Frontend must be submitted as web-src/ source; CI builds web/"
            )
        return
    if not (web_src / "pnpm-lock.yaml").is_file():
        raise Reject("web-src/ must include pnpm-lock.yaml")
    shutil.rmtree(src / "web", ignore_errors=True)
    proc = _run(["pnpm", "install", "--frozen-lockfile", "--ignore-scripts"], web_src)
    if proc.returncode != 0:
        raise Reject(f"pnpm install failed:\n{_tail(proc)}")
    # The author's link: path points at their local AB checkout; use this repo's
    linked = web_src / "node_modules" / "@autobangumi" / "plugin-ui"
    if linked.is_symlink() or linked.is_file():
        linked.unlink()
    elif linked.exists():
        shutil.rmtree(linked)
    linked.parent.mkdir(parents=True, exist_ok=True)
    linked.symlink_to(PLUGIN_UI, target_is_directory=True)
    proc = _run(["pnpm", "build"], web_src)
    if proc.returncode != 0:
        raise Reject(f"pnpm build failed:\n{_tail(proc)}")


def reject_symlinks(src: Path) -> None:
    """pack follows symlinks when reading files, so none are allowed in the packaged
    parts, or an author could put runner files (e.g. .git/config with a token) into
    the signed package."""
    for root, dirs, names in os.walk(src):
        dirs[:] = [d for d in dirs if d not in _PACK_EXCLUDE_DIRS]
        for name in dirs + names:
            if (Path(root) / name).is_symlink():
                raise Reject(
                    f"Symlinks not allowed: {(Path(root) / name).relative_to(src)}"
                )


def verify(
    entry: Entry, src: Path, old: Entry | None, old_version: str | None
) -> PluginManifest:
    """Manifest/entry consistency rules; runs no plugin code."""
    reject_symlinks(src)
    manifest, problems = check(src)
    if manifest is None or problems:
        raise Reject("ab-plugin validate failed: " + "; ".join(problems))
    if manifest.id != entry.id:
        raise Reject(
            f"File name {entry.id}.toml does not match plugin.toml id {manifest.id}"
        )
    if (BUILTIN_ROOT / entry.id).is_dir():
        raise Reject(f"id {entry.id} collides with a built-in plugin")
    if old is not None and old.repo != entry.repo:
        raise Reject("A listed plugin's repo cannot change: delist it, then relist it")
    if old_version is not None and Version(manifest.version) <= Version(old_version):
        raise Reject(f"version must be higher than the listed {old_version}")
    return manifest


def run_tests(src: Path) -> str:
    """Run the author's tests (at least 1, all passing); return pytest's result line."""
    if not (src / "tests").is_dir():
        raise Reject("Missing tests/: at least 1 test is required")
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "--rootdir",
        str(src),
    ]
    if (src / "pyproject.toml").is_file():
        cmd += ["-c", str(src / "pyproject.toml")]
    proc = _run([*cmd, str(src / "tests")], src)
    if proc.returncode == 5:
        raise Reject("No tests collected in tests/: at least 1 test is required")
    if proc.returncode != 0:
        raise Reject(f"Tests failed:\n{_tail(proc)}")
    return _tail(proc, 1)


def readme(src: Path) -> str:
    for name in ("README.md", "readme.md", "README"):
        if (src / name).is_file():
            return (
                (src / name)
                .read_bytes()[:README_LIMIT]
                .decode("utf-8", errors="ignore")
            )
    return ""


def load_catalog(path: Path | None) -> dict[str, dict]:
    """The published catalog: id → entry. Empty while the release does not exist yet.

    The signature is verified first: reused zips and listed versions are taken from
    it, so someone who can edit release assets but lacks the signing key cannot get a
    tampered zip re-signed by the next publish.
    """
    if path is None or not path.is_file():
        return {}
    data = path.read_bytes()
    sig_path = path.with_name(path.name + ".sig")
    pubkey = load_pem_public_key(PLUGIN_PUBKEY.read_bytes())
    assert isinstance(pubkey, Ed25519PublicKey)
    try:
        pubkey.verify(base64.b64decode(sig_path.read_text().strip()), data)
    except (FileNotFoundError, ValueError, InvalidSignature):
        raise SystemExit(f"Signature of {path} is invalid or missing") from None
    return {p["id"]: p for p in json.loads(data).get("plugins", [])}


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return _run(["git", *args], ROOT)


# --------------------------------------------------------------------- check


@dataclass
class Result:
    id: str
    ok: bool
    lines: list[tuple[str, str]]


def check_entry(
    plugin_id: str,
    base: str,
    head: str,
    published: dict[str, dict],
    out: Path,
    tmp: Path,
) -> Result:
    rel = f"plugins/registry/{plugin_id}.toml"
    lines: list[tuple[str, str]] = []
    try:
        if _git("ls-tree", head, rel).stdout.startswith("120000"):
            raise Reject("Entries must not be symlinks")
        entry = Entry.parse(plugin_id, _git("show", f"{head}:{rel}").stdout)
        old_text = _git("show", f"{base}:{rel}")
        old = (
            Entry.parse(plugin_id, old_text.stdout)
            if old_text.returncode == 0
            else None
        )
        # The published catalog gives the listed version: old commits may be gone
        old_version = (
            published[plugin_id]["version"] if plugin_id in published else None
        )
        url = f"https://github.com/{entry.repo}"
        tree = f"{url}/tree/{entry.commit}" + (
            "" if entry.path == "." else f"/{entry.path}"
        )
        lines.append(
            ("Review", f"{url}/compare/{old.commit}...{entry.commit}" if old else tree)
        )
        src = fetch(entry, tmp)
        has_web_src = (src / "web-src" / "package.json").is_file()
        build_web(src)
        manifest = verify(entry, src, old, old_version)
        version = (
            f"{old_version} → {manifest.version}" if old_version else manifest.version
        )
        lines.insert(0, ("Version", version))
        lines.append(("validate", "✓"))
        lines.append(("tests", f"✓ {run_tests(src)}"))
        lines.append(("Extension points", ", ".join(manifest.extension_points) or "—"))
        lines.append(("Permissions", ", ".join(manifest.permissions) or "none"))
        lines.append(("Frontend", "web-src/ (built by CI)" if has_web_src else "none"))
        archive = pack(src, out, manifest)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        lines.append(("zip", f"{archive.name} · sha256 {digest}"))
        if entry.sha256 != digest:
            raise Reject(
                f'Set sha256 = "{digest}" in the entry (now {entry.sha256 or "empty"})'
            )
        return Result(plugin_id, True, lines)
    except Reject as e:
        lines.append(("Rejected", str(e)))
    except Exception as e:  # noqa: BLE001 - one bad entry must not lose the summary
        lines.append(("Error", f"{type(e).__name__}: {e}"))
    return Result(plugin_id, False, lines)


def _diff(base: str, head: str, *args: str) -> list[str]:
    proc = _git("diff", "--name-only", f"{base}...{head}", *args)
    if proc.returncode != 0:
        raise SystemExit(proc.stderr)
    return proc.stdout.split()


def _cell(value: str) -> str:
    """Escape author text (test output etc.) so it cannot forge rows or links."""
    return html.escape(value).replace("|", "&#124;").replace("\n", "<br>")


def summary(results: list[Result], removed: list[str], others: list[str]) -> str:
    out = ["## Plugin index check", ""]
    if others:
        out += [
            f"> **Note** This PR also changes {len(others)} files outside "
            "`plugins/registry/`, which need separate review.",
            "",
        ]
    for r in results:
        out += [
            f"### {'✓' if r.ok else '✗'} {r.id}",
            "",
            "| Item | Result |",
            "| --- | --- |",
        ]
        out += [f"| {k} | {_cell(v)} |" for k, v in r.lines]
        out.append("")
    if removed:
        out += ["### Delisted", "", *[f"- {i}" for i in removed], ""]
    if not results and not removed:
        out.append("This PR does not change `plugins/registry/`.")
    return "\n".join(out)


def cmd_check(base: str, head: str, catalog: Path | None, out: Path) -> int:
    changed = sorted(
        PurePosixPath(p).stem
        for p in _diff(base, head, "--diff-filter=AMRT", "--", "plugins/registry")
    )
    removed = sorted(
        PurePosixPath(p).stem
        for p in _diff(base, head, "--diff-filter=D", "--", "plugins/registry")
    )
    others = [p for p in _diff(base, head) if not p.startswith("plugins/registry/")]
    published = load_catalog(catalog)
    with tempfile.TemporaryDirectory() as tmp:
        results = [
            check_entry(i, base, head, published, out, Path(tmp) / i) for i in changed
        ]
    print(summary(results, removed, others))
    return 0 if all(r.ok for r in results) else 1


# --------------------------------------------------------------------- publish


def plan(published: dict[str, dict], rebuild: bool) -> dict[str, list[str]]:
    """Entries whose source (repo, commit, path) and sha256 are unchanged reuse the
    published zip; the rest are rebuilt.
    """
    build: list[str] = []
    reuse: list[str] = []
    for entry in registry_entries():
        prev = published.get(entry.id, {})
        same = {
            k: prev.get(k, "." if k == "path" else None) for k in entry.source
        } == entry.source and prev.get("sha256") == entry.sha256
        (reuse if same and not rebuild else build).append(entry.id)
    return {"build": build, "reuse": reuse}


def build_one(plugin_id: str, out: Path) -> None:
    """Package one entry and write source.json (repo, commit, path, readme)."""
    entry = Entry.parse(plugin_id, (REGISTRY / f"{plugin_id}.toml").read_text("utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = fetch(entry, Path(tmp))
        build_web(src)
        manifest = verify(entry, src, None, None)
        archive = pack(src, out, manifest)
        source = {**entry.source, "readme": readme(src)}
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != entry.sha256:
        raise Reject(
            f"Built zip sha256 {digest} does not match the reviewed {entry.sha256}"
        )
    (out / "source.json").write_text(
        json.dumps(source, ensure_ascii=False), encoding="utf-8"
    )


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as resp:
        return resp.read()


def _zip_id(archive: Path) -> str:
    with zipfile.ZipFile(archive) as zf:
        return tomllib.loads(zf.read(MANIFEST_NAME).decode("utf-8"))["plugin"]["id"]


def collect(published: dict[str, dict], rebuild: bool, dist: Path, stage: Path) -> None:
    """Collect before signing: only registry entries, each zip's source verified.

    ``dist/plugin-<id>/`` holds each build-one output. Reused zips are downloaded
    here and never pass through a job that runs author code.
    """
    stage.mkdir(parents=True, exist_ok=True)
    todo = plan(published, rebuild)
    entries = {e.id: e for e in registry_entries()}
    sources: dict[str, dict[str, str]] = {}
    for plugin_id in todo["reuse"]:
        prev = published[plugin_id]
        data = _download(f"{RELEASE_BASE}/{prev['asset']}")
        if hashlib.sha256(data).hexdigest() != entries[plugin_id].sha256:
            raise SystemExit(f"{prev['asset']} does not match the entry sha256")
        (stage / prev["asset"]).write_bytes(data)
        sources[plugin_id] = {
            **entries[plugin_id].source,
            "readme": prev.get("readme", ""),
        }
    for plugin_id in todo["build"]:
        built = dist / f"plugin-{plugin_id}"
        zips = sorted(built.glob("*.zip"))
        if len(zips) != 1 or _zip_id(zips[0]) != plugin_id:
            raise SystemExit(
                f"{plugin_id} build output is not exactly one zip with a matching id"
            )
        # The build job ran author code: trust only the reviewed sha256 in the entry
        if (
            hashlib.sha256(zips[0].read_bytes()).hexdigest()
            != entries[plugin_id].sha256
        ):
            raise SystemExit(
                f"{plugin_id} build output does not match the entry sha256"
            )
        source = json.loads((built / "source.json").read_text("utf-8"))
        if {k: source.get(k) for k in entries[plugin_id].source} != entries[
            plugin_id
        ].source:
            raise SystemExit(
                f"{plugin_id} build output source does not match the registry"
            )
        shutil.copy2(zips[0], stage / zips[0].name)
        sources[plugin_id] = {
            **entries[plugin_id].source,
            "readme": str(source.get("readme", ""))[:README_LIMIT],
        }
    (stage / "sources.json").write_text(
        json.dumps(sources, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="check the entries changed by a PR")
    p.add_argument("--base", required=True)
    p.add_argument("--head", required=True)
    p.add_argument("--catalog", type=Path, help="the published catalog.json")
    p.add_argument("--out", required=True, type=Path)
    for name in ("plan", "collect"):
        p = sub.add_parser(name)
        p.add_argument("--catalog", type=Path)
        p.add_argument(
            "--rebuild",
            action="store_true",
            help="ignore published zips and rebuild all",
        )
        if name == "collect":
            p.add_argument("--dist", required=True, type=Path)
            p.add_argument("--out", required=True, type=Path)
    p = sub.add_parser("build-one")
    p.add_argument("id")
    p.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.cmd == "check":
            sys.exit(cmd_check(args.base, args.head, args.catalog, args.out))
        elif args.cmd == "plan":
            print(json.dumps(plan(load_catalog(args.catalog), args.rebuild)))
        elif args.cmd == "build-one":
            build_one(args.id, args.out)
        else:
            collect(load_catalog(args.catalog), args.rebuild, args.dist, args.out)
    except Reject as e:
        sys.exit(f"Error: {e}")
