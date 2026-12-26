FROM node:24-bookworm-slim AS web
WORKDIR /web
COPY apps/web/package*.json ./
RUN npm ci
COPY apps/web/ ./
RUN NEXT_TELEMETRY_DISABLED=1 TWIGGY_STATIC=1 npm run build

FROM python:3.13-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock alembic.ini ./
COPY apps/commerce apps/commerce
COPY apps/mcp apps/mcp
COPY apps/genie apps/genie
RUN uv sync --locked --all-packages --no-dev
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN python -c "from twiggy_commerce.seed import DEFAULT_ZIP, fetch_archive; fetch_archive(DEFAULT_ZIP)"
COPY --from=web /web/out /app/apps/web/out
COPY scripts/hosted.py scripts/hosted.py
# asyncpg verify-full otherwise looks for a per-user ~/.postgresql/root.crt.
ENV PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt
USER 10001
RUN python -c "import os, ssl; ssl.create_default_context(cafile=os.environ['PGSSLROOTCERT'])"
CMD ["python", "-m", "scripts.hosted"]
