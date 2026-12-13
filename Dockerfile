# syntax=docker/dockerfile:1.7
# Payday production image: one origin serving the built frontend and the FastAPI backend.
# Base images are pinned by digest; Dependabot or a manual bump refreshes them deliberately.

ARG NODE_IMAGE=node:24-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8
ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.9.18@sha256:5713fa8217f92b80223bc83aac7db36ec80a84437dbc0d04bbc659cae030d8c9

FROM ${UV_IMAGE} AS uv

# ── Stage 1: production frontend bundle ──────────────────────────────────────
FROM ${NODE_IMAGE} AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ── Stage 2: locked backend virtualenv (no dev tools) ────────────────────────
FROM ${PYTHON_IMAGE} AS backend
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/backend/.venv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY backend/src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

# ── Stage 3: minimal non-root runtime ────────────────────────────────────────
FROM ${PYTHON_IMAGE} AS runtime
LABEL org.opencontainers.image.title="payday" \
      org.opencontainers.image.description="Solana treasury payment-readiness agent (read-only, never signs)" \
      org.opencontainers.image.licenses="UNLICENSED"
# Apply Debian security fixes released after the base digest; Trivy gates what remains.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 payday \
 && useradd --system --uid 10001 --gid payday --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin payday \
 && install -d -o payday -g payday -m 0700 /var/lib/payday
# Code and evidence stay root-owned and read-only to the service user; only the volume is writable.
COPY --from=backend /app/backend /app/backend
COPY data /app/data
COPY docs/evidence /app/docs/evidence
COPY --from=frontend /src/frontend/dist /app/frontend/dist
ENV PATH=/app/backend/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PAYDAY_STATIC_DIR=/app/frontend/dist \
    PAYDAY_M5_LEDGER=/var/lib/payday/m5-usage.sqlite3 \
    PAYDAY_DEPLOYMENT_LEDGER=/var/lib/payday/deployment.sqlite3
WORKDIR /app/backend
USER 10001:10001
VOLUME ["/var/lib/payday"]
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import json,os,sys,urllib.request as u; port=int(os.getenv('PORT') or 8000); r=u.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=2); sys.exit(0 if json.load(r).get('status')=='ok' else 1)"]
CMD ["sh", "-c", "exec uvicorn payday.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --no-server-header"]
