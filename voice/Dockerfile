# Narration voice (Kokoro). Started by docker-compose.yml as the `voice` service.
# The two model files are mounted from the host (see docker-compose.yml), not copied into the image.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py .

EXPOSE 8880
# 0.0.0.0 is safe here: compose publishes no port for this service, so only containers on the
# compose network can reach it.
CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8880"]
