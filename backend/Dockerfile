# syntax=docker/dockerfile:1.7
# ResearchDex API image: multi-stage, locked dependencies, non-root runtime.

ARG PYTHON_VERSION=3.12

# ---------------------------------------------------------------- builder
FROM python:${PYTHON_VERSION}-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /usr/local/bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /build

# 1) Dependencies only (cached until pyproject.toml / uv.lock change).
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# 2) Our code.
COPY app ./app
COPY scripts ./scripts
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# ---------------------------------------------------------------- runtime
FROM python:${PYTHON_VERSION}-slim AS runtime

ARG APP_UID=10001
RUN groupadd --system --gid ${APP_UID} researchdex \
 && useradd --system --uid ${APP_UID} --gid researchdex --home-dir /app --shell /usr/sbin/nologin researchdex

# Fail closed: developer routes and the fake pipeline need an explicit non-production APP_ENV.
ENV APP_ENV=production \
    PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOG_FORMAT=json

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=researchdex:researchdex app ./app
COPY --chown=researchdex:researchdex scripts ./scripts
COPY --chown=researchdex:researchdex alembic.ini ./
COPY --chown=researchdex:researchdex migrations ./migrations
# The Stage 5 inference engine: trusted files copied into a sandbox per job, never imported here.
# Built with the named context `infer` (= infer/src/rdx_infer; compose and CI provide it).
COPY --from=infer --chown=researchdex:researchdex . ./infer/rdx_infer
# Stage 7: the image locks, the package allow-list and the harness wheel. Modal builds run
# images from them at submit time; the code resolves them at /infra/images (repository root "/").
# Named build context `images` = infra/images (compose and CI provide it, with the wheel built
# by `make harness-wheel` first). Owned by root: the app only reads them.
COPY --from=images . /infra/images

# Production state (spend logs, live recordings; app/core/config.py PRODUCTION_STATE_DIR). The
# 30 Nov incident: a named volume created on a root-owned mount point stays root-owned and the
# worker cannot write its spend log. Docker copies a mount point's ownership into a NEW volume,
# so creating the directory owned by the app user here fixes every volume made from now on.
# A volume made before this needs a one-off chown (docs/RUNBOOK.md "Upgrading the worker volume").
RUN install -d -o ${APP_UID} -g ${APP_UID} -m 0750 /var/lib/researchdex

USER researchdex
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
