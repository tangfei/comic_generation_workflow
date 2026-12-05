FROM node:22-bookworm-slim AS frontend
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.9.18 AS uv
FROM python:3.12.16-slim-bookworm
COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 libportaudio2 fonts-noto-cjk && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY --chown=1000:1000 . .
COPY --from=frontend --chown=1000:1000 /web/dist /app/frontend/dist
RUN mkdir -p data outputs && chown 1000:1000 data outputs
USER 1000:1000
ENV PATH="/app/.venv/bin:$PATH"
HEALTHCHECK --interval=20s --timeout=5s --start-period=40s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7870/api/health',timeout=3)"
CMD ["python", "-m", "comic_api"]
