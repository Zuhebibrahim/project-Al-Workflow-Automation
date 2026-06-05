# syntax=docker/dockerfile:1.7
FROM python:3.14-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build
COPY pyproject.toml README.md ./
COPY apps ./apps
COPY packages ./packages
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

RUN pip install --upgrade "pip>=25.1" "setuptools>=80" "wheel>=0.46" \
    && pip wheel --wheel-dir /wheels .

FROM python:3.14-slim AS runtime

RUN groupadd --gid 1000 app && useradd --uid 1000 --gid 1000 --create-home app \
    && apt-get update && apt-get install -y --no-install-recommends tini \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY --from=builder /wheels /wheels
COPY pyproject.toml README.md ./
COPY apps ./apps
COPY packages ./packages
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

# Upgrade pip/setuptools/wheel ahead of the app install so Trivy's
# HIGH/CRITICAL scan does not flag known-fixed bundled-tooling CVEs
# (e.g. CVE-2025-8869, CVE-2026-1703, CVE-2026-6357, CVE-2026-23949,
# CVE-2026-24049).
RUN pip install --no-cache-dir --upgrade "pip>=25.1" "setuptools>=80" "wheel>=0.46" \
    && pip install --no-cache-dir /wheels/*.whl \
    && rm -rf /wheels \
    && mkdir -p /tmp/app && chown -R app:app /tmp/app /app

USER app

ENTRYPOINT ["/usr/bin/tini", "--"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health').read()" || exit 1

CMD ["uvicorn", "apps.api.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
