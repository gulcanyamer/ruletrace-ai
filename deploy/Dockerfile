# syntax=docker/dockerfile:1
# Single-container demo: FastAPI serves the API and the exported frontend on one port.
# Build context: repository root.  docker build -f deploy/Dockerfile -t ruletrace-demo .
FROM node:22-alpine AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
# Optional CA for TLS-inspecting proxies: docker build --secret id=ca_bundle,src=/path/to/ca.crt
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_bundle; fi; \
    npm ci --no-audit --no-fund
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1 STATIC_EXPORT=1
RUN npm run build

FROM python:3.12-slim
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export PIP_CERT=/run/secrets/ca_bundle; fi; \
    pip install --no-cache-dir "uv>=0.8,<0.10"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi; \
    uv sync --frozen --no-dev --no-install-project
COPY backend/ruletrace ./ruletrace
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi; \
    uv sync --frozen --no-dev
COPY data/demo/documents /app/data/demo/documents
COPY eval /app/eval
COPY --from=frontend /app/out /app/web

RUN useradd --create-home --uid 1000 ruletrace && mkdir -p /app/var && chown -R ruletrace /app/var
USER ruletrace
ENV PATH="/app/backend/.venv/bin:$PATH" \
    RULETRACE_DATA_DIR=/app/var \
    RULETRACE_STATIC_DIR=/app/web \
    RULETRACE_READ_ONLY=true \
    RULETRACE_LOG_JSON=true
# Hosting platforms set PORT; 7860 is the local default.
EXPOSE 7860
CMD ["sh", "-c", "exec uvicorn ruletrace.api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
