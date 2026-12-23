# IONOLANDER API and processing CLI (CPU image; kernels run on the NumPy reference).
# Build from the repository root:  docker build -f backend/Dockerfile -t ionolander-api .
# NVIDIA GPUs: backend/Dockerfile.cuda (see docker-compose.gpu.yml). Metal is not available in containers.

FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Unprivileged user; data lives in the /data volume, never in the image.
RUN groupadd --system --gid 10001 iono \
 && useradd --system --uid 10001 --gid iono --home-dir /app --shell /usr/sbin/nologin iono \
 && mkdir -p /app /data \
 && chown iono:iono /data

WORKDIR /app

# Dependencies first (cached until pyproject.toml changes), then the source.
COPY backend/pyproject.toml backend/README.md ./
COPY backend/src ./src
RUN pip install ".[madrigal]"

# The event catalogue is part of the code base; downloaded and processed data are not.
COPY data/events.yaml /app/events.yaml

ENV IONOLANDER_DATA_DIR=/data \
    IONOLANDER_EVENTS=/app/events.yaml \
    IONOLANDER_DEVICE=cpu

USER iono
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]

CMD ["ionolander", "serve", "--host", "0.0.0.0", "--port", "8000"]
