FROM python:3.12-slim-bookworm

ENV HF_HOME=/data/huggingface \
    OMP_NUM_THREADS=2 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg git libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
    torch==2.6.0 torchaudio==2.6.0

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python -m pip install --no-cache-dir '.[mcp]'

CMD ["sh", "-ec", ": \"${PLAYGROUND_PASSWORD:?Set PLAYGROUND_PASSWORD}\"; exec chatterbox-mcp --host 0.0.0.0 --port \"${PORT:-8080}\" --data-dir /data/voices --origin \"https://${RAILWAY_PUBLIC_DOMAIN:?Set RAILWAY_PUBLIC_DOMAIN}\" --origin http://healthcheck.railway.app"]
