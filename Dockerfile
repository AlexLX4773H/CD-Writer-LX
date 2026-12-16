# syntax=docker/dockerfile:1

# Stage 1: Build React Frontend (always run on native builder platform; output is platform-agnostic static files)
FROM --platform=$BUILDPLATFORM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python Backend Runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

LABEL org.opencontainers.image.title="CD Writer LX" \
      org.opencontainers.image.description="Self-hosted optical disc archiver (CD-R, DVD-5, BD-25) for anime collections with CDBurnerXP (.dxp) and Epson Photo+ (.etdx) exports" \
      org.opencontainers.image.source="https://github.com/AlexLX4773H/CD-Writer-LX" \
      org.opencontainers.image.licenses="Apache-2.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ANIME_CONTAINER_ROOT=/media/anime \
    WINDOWS_HOST_ROOT=V:\\Anime \
    EXPORT_CONTAINER_ROOT=/exports \
    CONFIG_CONTAINER_ROOT=/config

RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg62-turbo zlib1g fonts-dejavu-core && \
    rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY --from=frontend-builder /app/frontend/dist ./static

# Optional build-time API key defaults (injected only if BuildKit secret `build_api_keys` is supplied).
# WARNING: Never bake private API keys into a publicly pulled registry image.
RUN --mount=type=secret,id=build_api_keys,required=false \
    if [ -s /run/secrets/build_api_keys ]; then \
      cp /run/secrets/build_api_keys /app/build_api_keys.json && \
      chmod 644 /app/build_api_keys.json; \
    fi

RUN mkdir -p /media/anime /exports /config
EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
