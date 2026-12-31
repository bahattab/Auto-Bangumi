# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:0.13-python3.14-alpine AS builder

WORKDIR /app
# Dependencies and app sources are precompiled to .pyc, so cold starts skip per-file compiles
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

# Install dependencies (cached layer)
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

# Copy application source
COPY backend/src ./src
RUN .venv/bin/python -m compileall -q src


FROM python:3.14-alpine AS runtime

RUN apk add --no-cache \
    bash \
    su-exec \
    shadow \
    tini \
    tzdata

ENV LANG="C.UTF-8" \
    TZ=Asia/Shanghai \
    PUID=1000 \
    PGID=1000 \
    UMASK=022

WORKDIR /app

# Copy venv and source from builder
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src .
COPY --chmod=755 entrypoint.sh /entrypoint.sh

# uv binary + baseline lock: when an online auto-update lands and the overlay uv.lock differs
# from the baseline, the entrypoint uses uv to sync dependencies into /app/.venv from the lock.
COPY --from=builder /usr/local/bin/uv /usr/local/bin/uv
COPY --from=builder /app/uv.lock /app/uv.lock

# Update signing public key: the trust root of online updates. It must live where the overlay
# never replaces it (under /app, not inside /app/module); boot_overlay verifies the retained
# bundle with it on every start. The private key exists only in the CI UPDATE_SIGNING_KEY
# secret. It is COPYed in with src; copying it again pins the trust root and guards layout moves.
COPY backend/src/ab_update_pubkey.pem /app/ab_update_pubkey.pem

# Write the image baseline version at build time, for boot_overlay to tell whether image or
# overlay is newer, and for the min_image_version check. CI injects the version via build-arg.
ARG VERSION=DEV_VERSION
RUN echo "${VERSION}" > /app/IMAGE_VERSION

# Add user
RUN mkdir -p /home/ab && \
    addgroup -S ab -g 911 && \
    adduser -S ab -G ab -h /home/ab -s /sbin/nologin -u 911

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 7892
VOLUME ["/app/config", "/app/data"]

# Liveness probe against the unauthenticated /health route; give the app
# room to run migrations on first boot before failures count.
# healthcheck.py reads the configured WebUI port and probes IPv4 then IPv6
# loopback (#1106).
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python /app/healthcheck.py

ENTRYPOINT ["tini", "-g", "--", "/entrypoint.sh"]
