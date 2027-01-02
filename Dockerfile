# Stage 1: Build React + Vite Dashboard (PWA)
FROM node:22-alpine AS frontend-builder
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ARG APP_BUILD_NUMBER=""
ARG APP_GIT_SHA=""
ARG APP_BUILD_TIME=""
ENV VITE_BUILD_NUMBER=${APP_BUILD_NUMBER} \
    VITE_GIT_SHA=${APP_GIT_SHA} \
    VITE_BUILD_TIME=${APP_BUILD_TIME}
RUN npm run build

# Stage 2: Slim Python 3.12 Backend serving API + Built Dashboard + UDP Receivers
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TELEMETRY_UDP_HOST=0.0.0.0 \
    LOCAL_SERVER_AUDIO=false

# Install Python dependencies
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Copy backend application & compiled frontend assets
COPY backend/app /app/backend/app
COPY --from=frontend-builder /src/frontend/dist /app/frontend/dist

ARG APP_BUILD_NUMBER=""
ARG APP_GIT_SHA=""
ARG APP_BUILD_TIME=""
ENV APP_BUILD_NUMBER=${APP_BUILD_NUMBER} \
    APP_GIT_SHA=${APP_GIT_SHA} \
    APP_BUILD_TIME=${APP_BUILD_TIME}

# Persistent runtime data volume (SQLite DB, Parquet laps, settings, car garage, audio)
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --shell /usr/sbin/nologin --create-home appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app/data
VOLUME ["/app/data"]

USER appuser
WORKDIR /app/backend

EXPOSE 8000/tcp
EXPOSE 20777/udp
EXPOSE 33740/udp

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
