FROM node:22-slim AS frontend-build

WORKDIR /workspace
RUN corepack enable && corepack prepare pnpm@10.26.1 --activate

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY artifacts/irtyshdev-crm/package.json ./artifacts/irtyshdev-crm/package.json
COPY lib/api-client-react/package.json ./lib/api-client-react/package.json
RUN pnpm install --filter @workspace/irtyshdev-crm... --frozen-lockfile

COPY artifacts/irtyshdev-crm ./artifacts/irtyshdev-crm
COPY lib/api-client-react ./lib/api-client-react
COPY tsconfig.base.json ./tsconfig.base.json
RUN PORT=8080 BASE_PATH=/ pnpm --filter @workspace/irtyshdev-crm run build

FROM python:3.11-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CRM_ENV=production \
    CRM_STATIC_DIR=/app/frontend \
    PORT=8080

WORKDIR /app
COPY artifacts/irtyshdev-crm/backend/requirements.txt ./requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt

COPY artifacts/irtyshdev-crm/backend/app ./app
COPY artifacts/irtyshdev-crm/backend/seed.py ./seed.py
COPY artifacts/irtyshdev-crm/backend/static ./static
COPY --from=frontend-build /workspace/artifacts/irtyshdev-crm/dist/public ./frontend

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
