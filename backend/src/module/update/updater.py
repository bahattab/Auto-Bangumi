"""Core of online auto-update: GitHub Release check + bundle download/verify/install.

Design points (see docs/plans and CLAUDE.md):

- The repository is fixed to this project (``EstrellaXD/Auto_Bangumi``); only its
  Releases are downloaded, never arbitrary URLs.
- ``check_update`` queries the Release list, picks the latest version by semver per
  channel (stable / beta including prereleases) and compares with the running
  version; the result is cached for about 15 minutes.
- ``apply_update`` downloads the bundle → checks sha256 → unpacks and reads the
  manifest → checks ``min_image_version`` compatibility → atomically promotes staging
  to current (old current moves to backup) → writes applied.json. The actual
  "restart to take effect" is triggered by the API layer (process exits and Docker's
  restart policy reruns the entrypoint's overlay logic).
- ``rollback`` swaps backup back to current (without a backup, the overlay is removed
  to return to the image version).

Overlay files live on the persistent volume ``config/updates/``, so they survive
container recreation.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import time
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import anyio
import httpx2
import semver
from pydantic import BaseModel

from module.conf import IMAGE_VERSION, VERSION
from module.database.migrations import CURRENT_SCHEMA_VERSION
from module.network.request_url import get_shared_client
from module.update.signing import DEFAULT_PUBKEY_PATH, verify_bundle_signature

logger = logging.getLogger(__name__)

# Fixed project repository; downloads from other sources are forbidden (security).
GITHUB_OWNER = "EstrellaXD"
GITHUB_REPO = "Auto_Bangumi"
_API_BASE = "https://api.github.com"

# check_update result cache lifetime (seconds).
_CACHE_TTL = 15 * 60

# Persistent overlay root (relative to cwd=/app, i.e. /app/config/updates).
DEFAULT_UPDATES_ROOT = Path("config") / "updates"

_DL_HEADERS = {"User-Agent": "AutoBangumi-Updater"}
_API_HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "AutoBangumi-Updater",
}


# --------------------------------------------------------------------------- Models


class UpdateCheckResult(BaseModel):
    """``GET /update/check`` response: latest remote version + local overlay state."""

    current: str
    latest: str | None = None
    has_update: bool = False
    channel: str = "stable"
    notes: str = ""
    published_at: str | None = None
    is_prerelease: bool = False
    bundle_url: str | None = None
    sha256_url: str | None = None
    signature_url: str | None = None
    # Local overlay state
    applied_version: str | None = None
    can_rollback: bool = False
    error: str | None = None


class ApplyResult(BaseModel):
    """Result of ``apply_update`` / ``rollback``."""

    success: bool
    message: str = ""
    version: str | None = None
    restart_required: bool = False


@dataclass
class Progress:
    """Online update progress, pushed to the frontend over SSE."""

    phase: str = "idle"  # idle|checking|downloading|verifying|unpacking|promoting|restarting|error|done
    percent: int = 0
    message: str = ""
    version: str | None = None
    restart_required: bool = False
    error: str | None = None


# --------------------------------------------------------------------------- Helpers


def _parse_semver(value: str) -> semver.VersionInfo | None:
    try:
        return semver.VersionInfo.parse(value.lstrip("v"))
    except ValueError, TypeError:
        return None


def _is_newer(candidate: str, base: str) -> bool:
    """Whether candidate is strictly newer than base (False if either is unparsable)."""
    a = _parse_semver(candidate)
    b = _parse_semver(base)
    if a is None or b is None:
        return False
    return a > b


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _reset_dir(path: Path) -> None:
    """Empty and recreate a directory (used for staging)."""
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _safe_extract(zip_path: Path, dest: Path) -> None:
    """Extract zip into dest, rejecting absolute paths / `..` escapes (zip-slip)."""
    _reset_dir(dest)
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            target = (dest / member).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"Unsafe path in bundle: {member}")
        zf.extractall(dest)


def _read_manifest(unpacked: Path) -> dict:
    manifest_path = unpacked / "manifest.json"
    with open(manifest_path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("manifest.json is not an object")
    return data


# --------------------------------------------------------------------------- Updater


class Updater:
    """Check / apply / roll back online updates. Dependencies (root, version, http
    client) can be injected for tests."""

    def __init__(
        self,
        *,
        root: Path | None = None,
        current_version: str | None = None,
        image_version: str | None = None,
        data_db: Path | None = None,
        app_root: Path | None = None,
        dependency_syncer: Callable[[Path], None] | None = None,
        client: httpx2.AsyncClient | None = None,
        owner: str = GITHUB_OWNER,
        repo: str = GITHUB_REPO,
        pubkey_path: Path | None = None,
    ) -> None:
        self.root = root if root is not None else DEFAULT_UPDATES_ROOT
        self.data_db = data_db if data_db is not None else Path("data") / "data.db"
        self.app_root = app_root if app_root is not None else Path(".")
        self.pubkey_path = (
            pubkey_path if pubkey_path is not None else DEFAULT_PUBKEY_PATH
        )
        self._dependency_syncer = dependency_syncer
        self.current_version = (
            current_version if current_version is not None else VERSION
        )
        self.image_version = (
            image_version if image_version is not None else IMAGE_VERSION
        )
        self._client = client
        self.owner = owner
        self.repo = repo
        self._lock = asyncio.Lock()
        self._cache: tuple[float, str, UpdateCheckResult] | None = None
        self.progress = Progress()

    # -------------------------------------------------------------- Progress

    def _set_progress(self, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self.progress, key, value)

    def progress_dict(self) -> dict:
        return asdict(self.progress)

    # -------------------------------------------------------------- HTTP

    async def _get_client(self) -> httpx2.AsyncClient:
        if self._client is not None:
            return self._client
        return await get_shared_client()

    async def _fetch_releases(self) -> list[dict]:
        client = await self._get_client()
        url = f"{_API_BASE}/repos/{self.owner}/{self.repo}/releases?per_page=20"
        resp = await client.get(url, headers=_API_HEADERS)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, list) else []

    async def _download_text(self, url: str) -> str:
        client = await self._get_client()
        resp = await client.get(url, headers=_DL_HEADERS)
        resp.raise_for_status()
        return resp.text

    async def _download_file(self, url: str, dest: Path) -> None:
        client = await self._get_client()
        dest.parent.mkdir(parents=True, exist_ok=True)
        async with client.stream("GET", url, headers=_DL_HEADERS) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0) or 0)
            done = 0
            # Write in a thread so large downloads do not block the event loop
            async with await anyio.open_file(dest, "wb") as f:
                async for chunk in resp.aiter_bytes(1 << 16):
                    await f.write(chunk)
                    done += len(chunk)
                    if total:
                        self._set_progress(
                            phase="downloading",
                            percent=min(100, int(done * 100 / total)),
                            message="downloading bundle",
                        )

    # -------------------------------------------------------------- Check

    def _find_bundle(
        self, assets: list[dict]
    ) -> tuple[str | None, str | None, str | None]:
        bundle_url: str | None = None
        sha_url: str | None = None
        sig_url: str | None = None
        for asset in assets:
            name = asset.get("name", "")
            url = asset.get("browser_download_url")
            if not name.startswith("update-bundle") or not url:
                continue
            if name.endswith(".zip.sha256"):
                sha_url = url
            elif name.endswith(".zip.sig"):
                sig_url = url
            elif name.endswith(".zip"):
                bundle_url = url
        return bundle_url, sha_url, sig_url

    def _pick_release(self, releases: list[dict], channel: str) -> dict | None:
        candidates: list[tuple[semver.VersionInfo, dict]] = []
        for rel in releases:
            if rel.get("draft"):
                continue
            if channel == "stable" and rel.get("prerelease"):
                continue
            ver = _parse_semver(rel.get("tag_name") or "")
            if ver is None:
                continue
            candidates.append((ver, rel))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        return candidates[-1][1]

    def _applied_version(self) -> str | None:
        applied = self.root / "applied.json"
        try:
            data = json.loads(applied.read_text(encoding="utf-8"))
            return data.get("version")
        except OSError, ValueError:
            return None

    def _local_state(self, result: UpdateCheckResult) -> UpdateCheckResult:
        result.applied_version = self._applied_version()
        result.can_rollback = (self.root / "backup").exists()
        return result

    async def check_update(
        self, channel: str = "stable", *, force: bool = False
    ) -> UpdateCheckResult:
        now = time.monotonic()
        if not force and self._cache is not None:
            ts, cached_channel, cached = self._cache
            if cached_channel == channel and now - ts < _CACHE_TTL:
                return self._local_state(cached.model_copy())

        try:
            releases = await self._fetch_releases()
        except Exception as exc:  # degrade gracefully on network errors
            logger.warning("release check failed: %s", exc)
            return self._local_state(
                UpdateCheckResult(
                    current=self.current_version,
                    channel=channel,
                    error=str(exc),
                )
            )

        latest = self._pick_release(releases, channel)
        if latest is None:
            return self._local_state(
                UpdateCheckResult(
                    current=self.current_version,
                    channel=channel,
                    error="no matching release found",
                )
            )

        latest_tag = (latest.get("tag_name") or "").lstrip("v")
        bundle_url, sha_url, sig_url = self._find_bundle(latest.get("assets") or [])
        has_update = (
            _is_newer(latest_tag, self.current_version) and bundle_url is not None
        )
        result = UpdateCheckResult(
            current=self.current_version,
            latest=latest_tag,
            has_update=has_update,
            channel=channel,
            notes=latest.get("body") or "",
            published_at=latest.get("published_at"),
            is_prerelease=bool(latest.get("prerelease")),
            bundle_url=bundle_url,
            sha256_url=sha_url,
            signature_url=sig_url,
        )
        self._cache = (now, channel, result)
        return self._local_state(result.model_copy())

    # -------------------------------------------------------------- Apply

    def _image_supports(self, min_image_version: str) -> bool:
        current = _parse_semver(self.image_version)
        required = _parse_semver(min_image_version)
        if current is None or required is None:
            # Do not apply an overlay when the image version is unparsable (dev/local
            # builds).
            return False
        return current >= required

    def _fail(self, message: str) -> ApplyResult:
        logger.warning("%s", message)
        self._set_progress(phase="error", error=message, message=message)
        return ApplyResult(success=False, message=message)

    def _promote(
        self,
        unpacked: Path,
        version: str,
        sha256: str,
        manifest: dict,
        db_snapshot: dict | None,
        schema_version_before: int | None,
        bundle_zip: Path | None = None,
        signature_b64: str | None = None,
    ) -> None:
        """Promote the unpacked staging to current, moving old current to backup."""
        current = self.root / "current"
        backup = self.root / "backup"
        if backup.exists():
            shutil.rmtree(backup)
        if current.exists():
            os.rename(current, backup)
        os.rename(unpacked, current)

        # Keep the verified zip + signature: boot_overlay re-verifies and unpacks from
        # the zip on every start (the trust boundary is on the image side; the
        # ab-writable current/ tree is not trusted). The old bundle moves to -backup
        # for rollback to swap back.
        if bundle_zip is not None and signature_b64 is not None:
            retained = self.root / "bundle.zip"
            retained_sig = self.root / "bundle.zip.sig"
            for src, dst in (
                (retained, self.root / "bundle-backup.zip"),
                (retained_sig, self.root / "bundle-backup.zip.sig"),
            ):
                if src.exists():
                    os.replace(src, dst)
            os.replace(bundle_zip, retained)
            retained_sig.write_text(signature_b64.strip(), encoding="utf-8")

        lockfile = current / "backend" / "uv.lock"
        lock_sha = _sha256_file(lockfile) if lockfile.exists() else None
        # schema_version_after cannot be recorded here: the new version's migrations
        # run only at next start, so reading the DB now still gives the old value.
        # Rollback reads the live DB to compare.
        applied = {
            "version": version,
            "applied_at": int(time.time()),
            "sha256": sha256,
            "lockfile_sha256": manifest.get("lockfile_sha256") or lock_sha,
            "schema_version_before": schema_version_before,
            "db_backup": db_snapshot,
        }
        (self.root / "applied.json").write_text(
            json.dumps(applied, indent=2), encoding="utf-8"
        )

    def _snapshot_database(self) -> tuple[dict | None, int | None]:
        """Back up the runtime SQLite DB before applying an overlay update."""
        schema_version = _read_db_schema_version(self.data_db)
        if not self.data_db.exists():
            return None, schema_version

        backup_dir = self.root / "db-backup"
        if backup_dir.exists():
            shutil.rmtree(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        dest = backup_dir / self.data_db.name

        # The sqlite3 backup API reads a consistent standalone snapshot through WAL;
        # it needs no (and must not have) the live DB's -wal/-shm sidecars: those
        # belong to another database instance, and pairing them corrupts WAL frames.
        with sqlite3.connect(self.data_db) as src, sqlite3.connect(dest) as dst:
            src.backup(dst)

        return (
            {
                "path": str(dest.relative_to(self.root)),
                "created_at": int(time.time()),
            },
            schema_version,
        )

    def _prepare_dependencies(self, unpacked: Path) -> None:
        """Resolve overlay dependencies before promotion so boot stays simple."""
        if self._dependency_syncer is not None:
            self._dependency_syncer(unpacked)
            return

        backend_dir = unpacked / "backend"
        overlay_lock = backend_dir / "uv.lock"
        if not overlay_lock.exists():
            return
        baseline_lock = self.app_root / "uv.lock"
        overlay_sha = _sha256_file(overlay_lock)
        baseline_sha = _sha256_file(baseline_lock) if baseline_lock.exists() else None
        if baseline_sha == overlay_sha:
            logger.info("Dependencies unchanged from image baseline; skip sync.")
            return

        uv = shutil.which("uv")
        if not uv:
            raise RuntimeError("uv not found on PATH; cannot sync update dependencies")

        env = dict(os.environ)
        env["UV_PROJECT_ENVIRONMENT"] = str((unpacked / ".venv").resolve())
        logger.info("Syncing overlay dependencies into staged venv.")
        subprocess.run(
            [uv, "sync", "--frozen", "--no-dev"],
            cwd=str(backend_dir),
            env=env,
            check=True,
        )

    def _restore_database_snapshot(self, applied: dict) -> int | None:
        # Only trust the snapshot recorded in applied.json; do not fall back to a
        # leftover db-backup/ directory, or a second rollback would restore a stale
        # snapshot from the previous update.
        snapshot = applied.get("db_backup") or {}
        rel_path = snapshot.get("path") if isinstance(snapshot, dict) else None
        if not rel_path:
            return None
        backup_db = self.root / rel_path
        if not backup_db.exists():
            return None

        self.data_db.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.data_db.with_name(self.data_db.name + ".rollback_tmp")
        shutil.copy2(backup_db, tmp)
        os.replace(tmp, self.data_db)
        # The snapshot is a standalone file from the backup API; leftover live -wal/-shm
        # must be removed.
        for suffix in ("-wal", "-shm"):
            sidecar = self.data_db.with_name(self.data_db.name + suffix)
            with contextlib.suppress(FileNotFoundError):
                sidecar.unlink()
        shutil.rmtree(backup_db.parent, ignore_errors=True)
        return _read_db_schema_version(self.data_db)

    async def apply_update(self, channel: str = "stable") -> ApplyResult:
        if self._lock.locked():
            return ApplyResult(
                success=False, message="an update is already in progress"
            )
        async with self._lock:
            try:
                self._set_progress(
                    phase="checking",
                    percent=0,
                    message="checking release",
                    version=None,
                    restart_required=False,
                    error=None,
                )
                result = await self.check_update(channel, force=True)
                if result.error:
                    return self._fail(f"check failed: {result.error}")
                if (
                    not result.has_update
                    or not result.bundle_url
                    or not result.sha256_url
                    or not result.latest
                ):
                    return self._fail("no update available")
                if not result.signature_url:
                    return self._fail(
                        "release has no bundle signature (.zip.sig); "
                        "refusing unsigned update"
                    )

                version = result.latest
                self.root.mkdir(parents=True, exist_ok=True)
                staging = self.root / "staging"
                await asyncio.to_thread(_reset_dir, staging)

                expected_raw = await self._download_text(result.sha256_url)
                expected_hash = expected_raw.strip().split()[0].lower()
                signature_b64 = await self._download_text(result.signature_url)

                zip_path = staging / "bundle.zip"
                await self._download_file(result.bundle_url, zip_path)

                self._set_progress(
                    phase="verifying", percent=100, message="verifying checksum"
                )
                actual_hash = (await asyncio.to_thread(_sha256_file, zip_path)).lower()
                if actual_hash != expected_hash:
                    return self._fail("sha256 mismatch; aborting update")
                if not await asyncio.to_thread(
                    verify_bundle_signature, zip_path, signature_b64, self.pubkey_path
                ):
                    return self._fail(
                        "bundle signature verification failed; aborting update"
                    )

                self._set_progress(phase="unpacking", message="unpacking bundle")
                unpacked = staging / "unpacked"
                await asyncio.to_thread(_safe_extract, zip_path, unpacked)
                manifest = await asyncio.to_thread(_read_manifest, unpacked)

                min_iv = manifest.get("min_image_version")
                if min_iv and not self._image_supports(str(min_iv)):
                    return self._fail(
                        f"image version {self.image_version} is too old for this "
                        f"update (requires >= {min_iv}); please pull a newer image"
                    )

                await asyncio.to_thread(self._prepare_dependencies, unpacked)
                db_snapshot, schema_version_before = await asyncio.to_thread(
                    self._snapshot_database
                )
                self._set_progress(phase="promoting", message="promoting update")
                await asyncio.to_thread(
                    self._promote,
                    unpacked,
                    version,
                    actual_hash,
                    manifest,
                    db_snapshot,
                    schema_version_before,
                    zip_path,
                    signature_b64,
                )
                self._cache = None  # version changed: invalidate the check cache

                self._set_progress(
                    phase="restarting",
                    percent=100,
                    message="update applied, restarting",
                    version=version,
                    restart_required=True,
                    error=None,
                )
                return ApplyResult(
                    success=True,
                    version=version,
                    restart_required=True,
                    message="update applied; restarting to take effect",
                )
            except Exception as exc:
                logger.exception("apply failed")
                return self._fail(f"apply failed: {exc}")

    # -------------------------------------------------------------- Rollback

    async def rollback(self) -> ApplyResult:
        async with self._lock:
            try:
                current = self.root / "current"
                backup = self.root / "backup"
                applied = self.root / "applied.json"
                applied_data: dict = {}
                with contextlib.suppress(OSError, ValueError):
                    applied_data = json.loads(applied.read_text(encoding="utf-8"))

                live_schema = _read_db_schema_version(self.data_db)
                if live_schema is not None and live_schema > CURRENT_SCHEMA_VERSION:
                    return self._fail(
                        "database schema is newer than this rollback code "
                        f"understands ({live_schema} > {CURRENT_SCHEMA_VERSION}); "
                        "refusing rollback"
                    )

                # The backup tree must be swapped back together with its verified
                # bundle: boot_overlay only trusts bundle.zip(.sig); without it the
                # swap would lose the current bundle.zip and the next start would
                # judge it "legacy/unsigned" and wipe it all, reporting success while
                # really on the image version. Backup trees left by old betas may have
                # no bundle-backup.zip; taking the "back to image version" branch is
                # then the honest outcome.
                has_signed_backup = (
                    backup.exists()
                    and (self.root / "bundle-backup.zip").exists()
                    and (self.root / "bundle-backup.zip.sig").exists()
                )
                if backup.exists() and not has_signed_backup:
                    logger.warning(
                        "Backup tree exists but its signed bundle is missing; "
                        "reverting to the image version instead of swapping."
                    )
                if has_signed_backup:
                    # Swap current <-> backup so the rollback itself can be undone.
                    swap = self.root / "_swap_tmp"
                    if swap.exists():
                        shutil.rmtree(swap)
                    if current.exists():
                        os.rename(current, swap)
                    os.rename(backup, current)
                    if swap.exists():
                        os.rename(swap, backup)

                    # Swap bundle.zip(.sig) and bundle-backup.zip(.sig) too: what
                    # boot_overlay verifies must match the current tree.
                    for name in ("bundle.zip", "bundle.zip.sig"):
                        cur = self.root / name
                        bak = self.root / name.replace("bundle", "bundle-backup", 1)
                        tmp = self.root / (name + ".swap_tmp")
                        if cur.exists():
                            os.replace(cur, tmp)
                        if bak.exists():
                            os.replace(bak, cur)
                        if tmp.exists():
                            os.replace(tmp, bak)

                    try:
                        version = _read_manifest(current).get("version")
                    except OSError, ValueError:
                        version = None
                    # Restore the snapshot only if the schema really advanced since
                    # apply (old code cannot read the new DB); otherwise keep the live
                    # DB so data written after the update is not lost.
                    snapshot_schema = applied_data.get("schema_version_before")
                    restored_schema = None
                    if (
                        live_schema is not None
                        and snapshot_schema is not None
                        and live_schema != snapshot_schema
                    ):
                        logger.warning(
                            "Schema advanced since update (%s -> %s); "
                            "restoring pre-update database snapshot. Data written "
                            "since the update will be lost.",
                            snapshot_schema,
                            live_schema,
                        )
                        restored_schema = self._restore_database_snapshot(applied_data)
                    else:
                        logger.info(
                            "Schema unchanged since update; keeping live database."
                        )
                    applied.write_text(
                        json.dumps(
                            {
                                "version": version,
                                "applied_at": int(time.time()),
                                "rolled_back": True,
                                "schema_version_before": live_schema,
                                "schema_version_after": restored_schema,
                            },
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    message = "rolled back to previous version; restarting"
                else:
                    # No (verifiable) backup: remove the overlay, back to the image's
                    # own version.
                    if current.exists():
                        shutil.rmtree(current)
                    if backup.exists():
                        shutil.rmtree(backup)
                    if applied.exists():
                        applied.unlink()
                    for name in (
                        "bundle.zip",
                        "bundle.zip.sig",
                        "bundle-backup.zip",
                        "bundle-backup.zip.sig",
                    ):
                        (self.root / name).unlink(missing_ok=True)
                    version = self.image_version
                    message = "reverted to image version; restarting"

                self._cache = None
                self._set_progress(
                    phase="restarting",
                    percent=100,
                    message=message,
                    version=version,
                    restart_required=True,
                    error=None,
                )
                return ApplyResult(
                    success=True,
                    version=version,
                    restart_required=True,
                    message=message,
                )
            except Exception as exc:
                logger.exception("rollback failed")
                return self._fail(f"rollback failed: {exc}")


# Process singleton shared by API and SSE so progress set during apply reaches SSE.
updater = Updater()


def get_update_progress() -> dict:
    """Current update progress for the SSE endpoint."""
    return updater.progress_dict()


def _read_db_schema_version(db_path: Path) -> int | None:
    if not db_path.exists():
        return None
    try:
        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name='schema_version'"
            ).fetchone()
            if row is None:
                return 0
            version = conn.execute(
                "SELECT version FROM schema_version WHERE id = 1"
            ).fetchone()
            return int(version[0]) if version else 0
    except sqlite3.Error as exc:
        logger.warning("failed to read DB schema version: %s", exc)
        return None
