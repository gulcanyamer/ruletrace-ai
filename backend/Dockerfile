# syntax=docker/dockerfile:1
# Build context: repository root (the API needs data/demo and eval/ as well as backend/).
FROM python:3.12-slim AS base
# Optional: behind a TLS-inspecting proxy, pass its CA with
#   docker build --secret id=ca_bundle,src=/path/to/ca.crt ...
# The certificate is mounted only during the RUN step and is not stored in the image.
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
COPY data/heldout/documents /app/data/heldout/documents
COPY eval /app/eval
COPY scripts /app/scripts

RUN useradd --create-home --uid 10001 ruletrace && mkdir -p /app/var && chown -R ruletrace /app/var
USER ruletrace
ENV PATH="/app/backend/.venv/bin:$PATH" RULETRACE_DATA_DIR=/app/var RULETRACE_LOG_JSON=true
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "ruletrace.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
