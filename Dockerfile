# Stage 1: Build React Frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python Backend Runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ANIME_CONTAINER_ROOT=/media/anime \
    WINDOWS_HOST_ROOT=V:\\Anime \
    EXPORT_CONTAINER_ROOT=/exports \
    CONFIG_CONTAINER_ROOT=/config

RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg62-turbo zlib1g && \
    rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY --from=frontend-builder /app/frontend/dist ./static

RUN mkdir -p /media/anime /exports /config
EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
