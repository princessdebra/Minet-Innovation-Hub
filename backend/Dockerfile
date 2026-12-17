# Backend: FastAPI API (also used for the background worker)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# ffmpeg builds the narrated lesson videos (slides + voice) in the worker.
# postgresql-client-16 (pg_dump, pg_restore) lets backup.py and restore.py run inside the container; it comes
# from the PostgreSQL project because a client must not be older than the server (postgres:16).
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl gnupg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor -o /usr/share/keyrings/pgdg.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/pgdg.gpg] https://apt.postgresql.org/pub/repos/apt $(. /etc/os-release && echo $VERSION_CODENAME)-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-client-16 \
    && rm -rf /var/lib/apt/lists/*

# Install dependencies first so this layer is cached until requirements.txt changes
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as a normal user, and give it a writable storage folder for uploads and certificates
RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /data/storage /data/backups \
    && chown -R appuser:appuser /app /data
USER appuser

ENV STORAGE_ROOT=/data/storage
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

# init_db.py creates the database and tables, and only seeds when the database is empty.
# It is safe to run on every start.
CMD ["sh", "-c", "python init_db.py && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
