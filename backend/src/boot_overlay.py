"""Apply the online-update overlay at container start (before the app, as root).

Called by entrypoint.sh before main.py:

    python /app/boot_overlay.py

Trust model: the persistent volume ``config/updates/`` is owned by ab (the app user)
and everything in it is **untrusted**. The only roots of trust are the public key
shipped in the image (``/app/ab_update_pubkey.pem``) and the CI-signed ``bundle.zip``
+ ``bundle.zip.sig``. So every start re-verifies the retained zip, and the module
tree / frontend dist are **unpacked directly from the verified zip**, never copied from
the ab-writable ``current/`` directory: otherwise an attacker with ab privileges could
forge applied.json/current to make root place arbitrary code in /app, persisting across
image upgrades. ``ab_sdk`` is treated like module (bundled since 4.0; module depends
on the same SDK version).

Version comparison also uses the manifest inside the zip: the overlay applies only if
newer than the image baseline (``/app/IMAGE_VERSION``), else the stale overlay is
discarded and the image version runs.

The staged ``.venv`` is preinstalled at apply time by the app (as ab) from the verified
lockfile and cannot be signed by CI; boot only copies it and never executes it, and ab
loads it at runtime, so tampering at most keeps ab-level persistence (which the
attacker already has) and is no privilege escalation.

Key constraint: this script lives at ``/app/boot_overlay.py``, **not** inside the
``/app/module`` the overlay replaces, so decisions are always made by the image's own
stable version; verification here is the security boundary (the apply-time check runs
in possibly overlaid module code and is only early-failure UX). No failing step may
block startup: log it and continue with the image version.
"""

import errno
import logging
import os
import shutil
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO, format="[%(asctime)s] %(levelname)s: [BootOverlay] %(message)s"
)
logger = logging.getLogger("boot_overlay")

APP_ROOT = Path("/app")
UPDATES_ROOT = APP_ROOT / "config" / "updates"
IMAGE_VERSION_PATH = APP_ROOT / "IMAGE_VERSION"
PUBKEY_PATH = APP_ROOT / "ab_update_pubkey.pem"


def _parse_semver(value: str):
    """Parse semver, None on failure. semver is a base dependency in the image venv."""
    try:
        import semver

        return semver.VersionInfo.parse(value.strip().lstrip("v"))
    except Exception:
        return None


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _read_applied(updates_root: Path) -> dict | None:
    import json

    applied = updates_root / "applied.json"
    try:
        data = json.loads(applied.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except OSError, ValueError:
        return None


def _clear_and_fill(dst: Path, src: Path) -> None:
    """Empty dst's children then copy from src (non-atomic core of the EXDEV
    fallback)."""
    for child in list(dst.iterdir()):
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    for child in src.iterdir():
        target = dst / child.name
        if child.is_dir() and not child.is_symlink():
            shutil.copytree(child, target)
        else:
            shutil.copy2(child, target)


def _replace_contents(dst: Path, src: Path) -> None:
    """Make dst's children match src without renaming dst itself.

    This is the EXDEV fallback: overlayfs refuses to rename a lower-layer image
    directory across mount boundaries, but per-file delete/write triggers copy-up, so
    it works. Not atomic: a mid-way failure (disk full / IO error) would leave an
    "emptied but not refilled" tree and an ImportError crash loop. So snapshot dst's
    contents to .ab_bak first: if the snapshot fails, dst is untouched and we give up;
    if filling fails, restore the old tree before raising, so dst is always either the
    new tree or the old one.
    """
    backup = dst.parent / (dst.name + ".ab_bak")
    if backup.exists():
        shutil.rmtree(backup)
    shutil.copytree(dst, backup)
    try:
        _clear_and_fill(dst, src)
    except BaseException:
        try:
            _clear_and_fill(dst, backup)
            # The restore also copies as root: owner becomes root again, and 600 mode
            # under a restrictive UMASK would leave ab unable to read the restored
            # tree, so hand it back to the app user too (the success path's chown is
            # in the caller, which the exception path never reaches).
            _chown_app_tree(dst)
        except Exception:
            logger.critical(
                "Failed to restore %s from its snapshot after a partial "
                "overlay write; the tree may be incomplete.",
                dst,
            )
        raise
    finally:
        shutil.rmtree(backup, ignore_errors=True)


def _chown_app_tree(path: Path) -> None:
    """Hand the tree the overlay just placed back to the app user (ab).

    boot_overlay runs as root; extractall/copytree permissions follow UMASK
    (entrypoint already ran ``umask ${UMASK}``), so a restrictive one (e.g. 077) gives
    600/700 root:root and main.py running as ab cannot read /app/module: an ImportError
    crash loop. chown to ab after writing makes readability independent of UMASK
    (3.2's full recursive chown of /app on every start is gone, so it must be done
    here). Only the freshly written tree is touched, avoiding needless overlayfs
    copy-up of image layer files.
    """
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return
    try:
        import pwd

        pwd.getpwnam("ab")
    except ImportError, KeyError:
        logger.warning("User 'ab' not found; skipping ownership fix for %s", path)
        return
    import subprocess

    subprocess.run(["chown", "-R", "ab:ab", str(path)], check=False)


def _replace_tree(src: Path, dst: Path) -> None:
    """Atomically replace dst with src (copy to .new, rename to swap, clean up .old).

    Directories like ``/app/module`` come from the image's overlayfs lower layer, and
    some overlay/kernel combinations cannot rename a lower directory to a new path,
    raising ``EXDEV`` (Errno 18, cross-device link): the root cause of online update
    "reports success but stays on the old version" under bind mount/overlay layouts.
    dst is then unchanged (rename is atomic), so fall back to replacing its contents in
    place.
    """
    parent = dst.parent
    parent.mkdir(parents=True, exist_ok=True)
    tmp = parent / (dst.name + ".ab_new")
    old = parent / (dst.name + ".ab_old")
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(src, tmp)
    if old.exists():
        shutil.rmtree(old)
    try:
        if dst.exists():
            os.rename(dst, old)
        os.rename(tmp, dst)
        if old.exists():
            shutil.rmtree(old)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        logger.warning(
            "Cannot rename %s across the mount boundary (EXDEV); "
            "replacing its contents in place instead.",
            dst,
        )
        # If the previous step partly moved dst to old, restore it first so dst exists.
        if not dst.exists() and old.exists():
            shutil.copytree(old, dst)
        _replace_contents(dst, tmp)
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)


def _sha256_file(path: Path) -> str | None:
    import hashlib

    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


# Hash of the uv.lock /app/.venv currently matches; missing means the image venv.
_VENV_LOCK_MARKER = ".ab-lock-sha256"


def _sync_venv_to_lock(
    verified_root: Path, app_root: Path, baseline_lock: Path | None
) -> None:
    """Align /app/.venv with the uv.lock of the effective overlay.

    Normally dependencies are preinstalled into the staged .venv at apply time and this
    does nothing; only when the overlay has a uv.lock but no staged .venv (rollback to
    an old overlay, or one written by an old updater) and the lock differs from the
    venv's current one, run one uv sync, or old code after rollback would run on new
    dependencies and crash at startup.

    ``verified_root`` must be the **unpack directory of the verified zip**
    (pyproject/uv.lock trusted). uv sync never runs as root: lockfile-driven build
    hooks are arbitrary code execution, i.e. escalation as root; when started as root,
    drop to ab.
    Failures are only logged: starting with the existing venv beats hanging at start.
    """
    overlay_lock = verified_root / "backend" / "uv.lock"
    if not overlay_lock.exists():
        return
    image_lock = baseline_lock if baseline_lock is not None else app_root / "uv.lock"
    desired = _sha256_file(overlay_lock)
    marker = app_root / ".venv" / _VENV_LOCK_MARKER
    actual = _read_text(marker) or (
        _sha256_file(image_lock) if image_lock.exists() else None
    )
    if desired is None or actual == desired:
        return

    uv = shutil.which("uv")
    if not uv:
        logger.error("uv not found; cannot reconcile venv with overlay lockfile.")
        return

    import subprocess

    env = dict(os.environ)
    env["UV_PROJECT_ENVIRONMENT"] = str((app_root / ".venv").resolve())
    run_kwargs: dict = {}
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        try:
            import pwd

            pwd.getpwnam("ab")
        except ImportError, KeyError:
            logger.error("User 'ab' not found; refusing to run uv sync as root.")
            return
        # Hand the venv to ab before dropping privileges, or it cannot write.
        subprocess.run(["chown", "-R", "ab:ab", str(app_root / ".venv")], check=False)
        env["HOME"] = "/home/ab"
        run_kwargs = {"user": "ab", "group": "ab"}
    logger.info("No staged venv; syncing /app/.venv against overlay uv.lock.")
    try:
        subprocess.run(
            [uv, "sync", "--frozen", "--no-dev"],
            cwd=str(verified_root / "backend"),
            env=env,
            check=True,
            **run_kwargs,
        )
        marker.write_text(desired, encoding="utf-8")
    except Exception as exc:
        logger.error("venv reconcile failed; continuing with existing venv: %s", exc)


def _clear_overlay(updates_root: Path) -> None:
    """Discard stale/untrusted overlay markers and bundle to return to the image
    version."""
    try:
        for name in (
            "applied.json",
            "bundle.zip",
            "bundle.zip.sig",
            "bundle-backup.zip",
            "bundle-backup.zip.sig",
        ):
            target = updates_root / name
            if target.exists():
                target.unlink()
        logger.info("Cleared stale overlay marker; running image version.")
    except OSError as exc:
        logger.warning("Failed to clear stale overlay: %s", exc)


def _verify_bundle(bundle: Path, sig: Path, pubkey_path: Path) -> bool:
    """Verify the bundle's ed25519 signature with the image public key; any failure
    rejects the overlay."""
    import base64

    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
    except ImportError:
        logger.error("cryptography unavailable; refusing overlay.")
        return False
    try:
        public_key = load_pem_public_key(pubkey_path.read_bytes())
        if not isinstance(public_key, Ed25519PublicKey):
            logger.error("Overlay pubkey is not ed25519; refusing overlay.")
            return False
        signature = base64.b64decode(sig.read_text().strip(), validate=True)
        public_key.verify(signature, bundle.read_bytes())
        return True
    except Exception as exc:
        logger.error("Bundle signature verification failed: %s", exc)
        return False


def _read_zip_manifest(bundle: Path) -> dict | None:
    import json
    import zipfile

    try:
        with zipfile.ZipFile(bundle) as zf:
            data = json.loads(zf.read("manifest.json"))
            return data if isinstance(data, dict) else None
    except Exception:
        return None


def _safe_extract_zip(bundle: Path, dest: Path) -> None:
    """Unpack the verified zip to dest, rejecting absolute paths / `..` escapes
    (zip-slip)."""
    import zipfile

    dest_resolved = dest.resolve()
    with zipfile.ZipFile(bundle) as zf:
        for member in zf.namelist():
            target = (dest / member).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"Unsafe path in bundle: {member}")
        zf.extractall(dest)


def apply_overlay(
    app_root: Path = APP_ROOT,
    updates_root: Path = UPDATES_ROOT,
    image_version_path: Path = IMAGE_VERSION_PATH,
    baseline_lock: Path | None = None,
    pubkey_path: Path = PUBKEY_PATH,
) -> bool:
    """Verify and apply the overlay; returns whether it was actually applied (for test
    assertions)."""
    import tempfile

    applied = _read_applied(updates_root)
    bundle = updates_root / "bundle.zip"
    sig = updates_root / "bundle.zip.sig"

    if not bundle.exists() or not sig.exists():
        if applied:
            logger.warning(
                "Overlay marker present but signed bundle is missing; "
                "refusing legacy/unsigned overlay."
            )
            _clear_overlay(updates_root)
        else:
            logger.info("No applied overlay; using image version.")
        return False

    if not _verify_bundle(bundle, sig, pubkey_path):
        _clear_overlay(updates_root)
        return False

    # The version comes from the manifest in the verified zip; ab-writable applied.json
    # is only UI state.
    manifest = _read_zip_manifest(bundle) or {}
    overlay_version = str(manifest.get("version") or "")
    image_version = _read_text(image_version_path) or "DEV_VERSION"

    overlay_ver = _parse_semver(overlay_version)
    image_ver = _parse_semver(image_version)
    if overlay_ver is None or image_ver is None:
        logger.warning(
            "Cannot compare overlay (%s) vs image (%s); using image version.",
            overlay_version,
            image_version,
        )
        return False

    if overlay_ver <= image_ver:
        logger.info(
            "Image version %s >= overlay %s; image wins.",
            image_version,
            overlay_version,
        )
        _clear_overlay(updates_root)
        return False

    logger.info(
        "Applying overlay version %s over image %s (signature verified).",
        overlay_version,
        image_version,
    )
    # Unpack the module tree and frontend dist from the verified zip into a root-private
    # temp dir, never copying from the ab-writable current/.
    tmp = Path(tempfile.mkdtemp(prefix="ab-overlay-"))
    try:
        try:
            _safe_extract_zip(bundle, tmp)
        except Exception as exc:
            logger.error("Failed to unpack verified bundle: %s", exc)
            return False

        # module depends on the same ab_sdk version, both trees are needed: swapping
        # only one raises ImportError at startup.
        # ponytail: the two swaps are not one transaction; if module fails after ab_sdk
        # is swapped, the new SDK + old module remain. True atomicity needs both trees
        # in one directory renamed together.
        trees = [
            (tmp / "backend" / "src" / name, app_root / name)
            for name in ("ab_sdk", "module")
        ]
        if not all(src.exists() for src, _ in trees):
            logger.warning("Verified bundle lacks the module or ab_sdk tree; skipping.")
            return False

        for src, dst in trees:
            try:
                _replace_tree(src, dst)
            except Exception as exc:
                logger.error("Failed to overlay %s tree: %s", dst.name, exc)
                return False
            _chown_app_tree(dst)

        src_dist = tmp / "webui-dist"
        if src_dist.exists():
            try:
                _replace_tree(src_dist, app_root / "dist")
                _chown_app_tree(app_root / "dist")
            except Exception as exc:
                logger.error("Failed to overlay webui dist: %s", exc)

        # staged venv: see module docstring; only copy, never execute as root.
        src_venv = updates_root / "current" / ".venv"
        if src_venv.exists():
            try:
                _replace_tree(src_venv, app_root / ".venv")
                lock_sha = _sha256_file(tmp / "backend" / "uv.lock")
                if lock_sha:
                    (app_root / ".venv" / _VENV_LOCK_MARKER).write_text(
                        lock_sha, encoding="utf-8"
                    )
                _chown_app_tree(app_root / ".venv")
            except Exception as exc:
                logger.error("Failed to overlay staged venv: %s", exc)
        else:
            try:
                _sync_venv_to_lock(tmp, app_root, baseline_lock)
            except Exception as exc:
                logger.error("Failed to reconcile venv with overlay lock: %s", exc)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    logger.info("Overlay applied successfully.")
    return True


def main() -> int:
    try:
        apply_overlay()
    except Exception as exc:  # never block startup
        logger.error("Overlay application errored, continuing boot: %s", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
