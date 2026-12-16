# Inference storefront image: serves `inference-storefront` with its own
# /app/data volume. No network provisioning, so no zerotier/NET_ADMIN/sudo.
#
# --platform=linux/amd64 is intentional: production targets x86_64, and
# alkahest_py's wheel is resolved for that platform.

ARG PYTHON_VERSION=3.13

FROM --platform=linux/amd64 ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-bookworm-slim AS builder

# No UV_COMPILE_BYTECODE: builds under x86 emulation where uv's
# bytecode-compile workers deadlock under Rosetta sporadically.
ENV UV_LINK_MODE=copy
ENV UV_HTTP_TIMEOUT=120
ENV UV_HTTP_RETRIES=10

RUN apt-get update && apt-get install -y --no-install-recommends git g++ && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# The project sits at the same depth below /repo as in the repository, so the
# lock's relative wheelhouse path resolves to /repo/.dist. uv_project.py
# reinstalls internal packages so a cached same-version wheel is never reused.
# The wheelhouse's digest (scripts/wheelhouse_digest.py) keys the install's cache.
ARG WHEELHOUSE_DIGEST
COPY .dist/ /repo/.dist/
COPY scripts/uv_project.py /repo/scripts/uv_project.py
COPY domains/inference/storefront/pyproject.toml domains/inference/storefront/uv.lock /repo/domains/inference/storefront/
ENV UV_PROJECT_ENVIRONMENT=/app/.venv

ARG GAR_STG_READER_KEY=""
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ -n "${GAR_STG_READER_KEY}" ]; then \
        export UV_INDEX_ALKAHEST_GAR_USERNAME="_json_key" && \
        export UV_INDEX_ALKAHEST_GAR_PASSWORD="$(echo "${GAR_STG_READER_KEY}" | tr -d '\n' | python3 -c 'import sys,json; print(json.dumps(json.loads(sys.stdin.read())))' 2>/dev/null || echo "${GAR_STG_READER_KEY}")"; \
    fi && \
    python3 /repo/scripts/uv_project.py image --project /repo/domains/inference/storefront -- --no-dev --no-install-project

# Installed from its staged wheel; the runtime image never receives source.
RUN --mount=type=cache,target=/root/.cache/uv \
    python3 /repo/scripts/uv_project.py install-wheel --project /repo/domains/inference/storefront

# Stage 2: runtime
FROM --platform=linux/amd64 ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-bookworm-slim AS runtime

ENV UV_HTTP_RETRIES=10
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/* && \
    useradd -m -s /bin/sh appuser && mkdir -p /app/data && chown -R appuser:appuser /app
USER appuser
WORKDIR /app

# The digest of the wheelhouse this image installed, which loading a release
# candidate requires to be the digest of the wheelhouse it stores. Set before
# the cross-stage copy, which Podman could otherwise reuse from a build of
# another wheelhouse.
ARG WHEELHOUSE_DIGEST
LABEL org.arkhai.wheelhouse-digest="${WHEELHOUSE_DIGEST}"

COPY --chown=appuser:appuser --from=builder /app/.venv ./.venv
ENV PATH="/app/.venv/bin:$PATH"
# Dynaconf config layering looks under $XDG_CONFIG_HOME/arkhai/; the
# operator's TOML is bind-mounted at /etc/arkhai/storefront.toml.
ENV XDG_CONFIG_HOME="/etc"
VOLUME ["/app/data"]



ARG PORT=8000
ENV PORT=${PORT}
EXPOSE ${PORT}

# The listener and the health check both read PORT, so a build or run that sets
# it moves them together.
HEALTHCHECK --interval=10s --timeout=5s --retries=6 --start-period=10s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://localhost:' + os.environ['PORT'] + '/health')" || exit 1

# The migration command runs before the storefront, which refuses a database
# it has not migrated.
CMD ["sh", "-c", "inference-storefront-migrate && exec inference-storefront serve --host 0.0.0.0 --port \"$PORT\""]
