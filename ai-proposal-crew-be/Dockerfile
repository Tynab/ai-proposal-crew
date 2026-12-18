FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CREWAI_STORAGE_DIR=/app/.crewai \
    CREWAI_DISABLE_TELEMETRY=true

WORKDIR /app
# requirements.txt is a lock file with hashes (see README): the image gets exactly the tested versions.
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/.crewai \
    && chown -R appuser:appuser /app
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser migrations ./migrations
COPY --chown=appuser:appuser app ./app

USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"
# Client IPs come from X-Forwarded-For only when the request arrives from an address listed in
# FORWARDED_ALLOW_IPS (uvicorn reads it; default 127.0.0.1). Docker Compose sets it because the
# backend is reachable only from inside its network, behind the Caddy proxy that rewrites the header.
# Jobs run inside the API process, so keep a single worker (see README).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
