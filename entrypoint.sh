#!/bin/bash
# shellcheck shell=bash

umask ${UMASK}

if [ -f /config/bangumi.json ]; then
    mv /config/bangumi.json /app/data/bangumi.json
    # Created as root by the mv; the gated chown below may skip the tree walk,
    # so fix this one legacy file explicitly.
    chown ab:ab /app/data/bangumi.json
fi

groupmod -o -g "${PGID}" ab
usermod -o -u "${PUID}" ab

# The restart loop puts the shell between tini and the app, so it must forward signals and wait
# for the app to exit, or on docker stop the shell dies first, tini exits with it and python is
# cut off by SIGKILL (before SQLite WAL reaches disk).
child=""
forward_signal() {
    if [ -n "${child}" ]; then
        kill -TERM "${child}" 2>/dev/null
        wait "${child}"
        exit $?
    fi
    exit 0
}
trap forward_signal TERM INT

while true; do
    # Apply the persistent volume's online-update overlay (before the app starts, as root). The
    # script already has try/except; the extra `|| true` means an overlay failure never blocks start.
    python /app/boot_overlay.py || true

    # Recursive chown of the mounted volumes is O(files): a large poster cache
    # on a NAS makes it the dominant cost of every container start. Only walk
    # the tree when ownership actually needs fixing — first run or a changed
    # PUID/PGID — recorded by a marker. /home/ab is image-internal and tiny, so
    # chown it every time.
    chown ab:ab -R /home/ab
    own_marker="/app/config/.ab_owner"
    want="${PUID}:${PGID}"
    if [ "$(cat "${own_marker}" 2>/dev/null)" != "${want}" ] ||
        [ "$(stat -c '%u:%g' /app/data 2>/dev/null)" != "${want}" ] ||
        [ "$(stat -c '%u:%g' /app/config 2>/dev/null)" != "${want}" ]; then
        # chown first, write the marker after: if interrupted (container stop/crash) or partly failed
        # (NAS/root-squash errors), the next start must redo the tree walk, or a half-done ownership
        # state would be recorded as "done" and never self-heal.
        if chown ab:ab -R /app/data /app/config; then
            echo "${want}" >"${own_marker}"
        fi
    fi

    su-exec "${PUID}:${PGID}" python main.py &
    child=$!
    wait "${child}"
    status=$?
    child=""

    if [ -f /app/config/updates/.restart ]; then
        rm -f /app/config/updates/.restart
        continue
    fi

    exit "${status}"
done
