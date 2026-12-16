ARG PYTHON_VERSION=3.13

# Stage 1: install deps into a venv. Built from the repo root so the internal wheels in .dist/ resolve.
FROM --platform=linux/amd64 ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-bookworm-slim AS builder

ENV UV_LINK_MODE=copy
# PyPI intermittently 5xxs on internal-name lookups that should 404, so retry;
# the timeout makes a wedged connection (podman's gvproxy) retry instead of hang.
ENV UV_HTTP_TIMEOUT=120
ENV UV_HTTP_RETRIES=10

WORKDIR /app

# The project sits at the same depth below /repo as in the repository, so the
# committed lock's relative wheelhouse resolves to /repo/.dist. uv_project.py
# reinstalls the internal packages so a cached same-version wheel is never reused.
# The wheelhouse's digest (scripts/wheelhouse_digest.py) keys the install's cache.
ARG WHEELHOUSE_DIGEST
COPY .dist/ /repo/.dist/
COPY scripts/uv_project.py /repo/scripts/uv_project.py
COPY domains/inference/service/pyproject.toml domains/inference/service/uv.lock /repo/domains/inference/service/
ENV UV_PROJECT_ENVIRONMENT=/app/.venv
# The project's own wheel installs the service and its console scripts, the
# migration command among them.
RUN --mount=type=cache,target=/root/.cache/uv \
    python3 /repo/scripts/uv_project.py image --project /repo/domains/inference/service -- --no-dev --no-install-project && \
    python3 /repo/scripts/uv_project.py install-wheel --project /repo/domains/inference/service

# Stage 2: lean runtime.
FROM --platform=linux/amd64 python:${PYTHON_VERSION}-slim AS runtime

WORKDIR /app
RUN useradd --create-home --uid 1000 --shell /bin/bash appuser && \
    mkdir -p /app/data && chown -R appuser:appuser /app

# The digest of the wheelhouse this image installed, which loading a release
# candidate requires to be the digest of the wheelhouse it stores. Set before
# the cross-stage copy, which Podman could otherwise reuse from a build of
# another wheelhouse.
ARG WHEELHOUSE_DIGEST
LABEL org.arkhai.wheelhouse-digest="${WHEELHOUSE_DIGEST}"

COPY --from=builder --chown=appuser:appuser /app/.venv ./.venv
ENV PATH="/app/.venv/bin:$PATH"
# Persist the SQLite DB on the named volume mounted at /app/data.
ENV INFERENCE_DATABASE_URL="sqlite:////app/data/inference.db"
VOLUME ["/app/data"]
USER appuser

ARG PORT=8086
ENV INFERENCE_PORT=${PORT}
EXPOSE ${PORT}

# The listener and the health check both read INFERENCE_PORT, so a build or run
# that sets it moves them together.
HEALTHCHECK --interval=10s --timeout=5s --retries=6 --start-period=10s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://localhost:' + os.environ['INFERENCE_PORT'] + '/health')" || exit 1

# The migration command runs before the application, which refuses a database
# it has not migrated.
CMD ["sh", "-c", "inference-service-migrate && exec uvicorn inference_service.main:app --host 0.0.0.0 --port \"$INFERENCE_PORT\""]
