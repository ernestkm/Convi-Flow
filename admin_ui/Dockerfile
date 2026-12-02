# Developed By Ernest Manamela
# syntax=docker/dockerfile:1

# Build the operator console, then serve the static assets from the FastAPI
# backend. The engine image stays independent and installs only the repository
# root requirements.txt.

FROM node:22.20.0-alpine AS frontend

WORKDIR /build

COPY admin_ui/frontend/package.json admin_ui/frontend/package-lock.json ./
RUN npm ci

COPY admin_ui/frontend/ ./
RUN npm run build


FROM python:3.11.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN groupadd --system --gid 10002 conviflow-ui \
    && useradd --system --uid 10002 --gid conviflow-ui --home-dir /app conviflow-ui

WORKDIR /app

COPY admin_ui/backend/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY --chown=conviflow-ui:conviflow-ui admin_ui/backend/convi_ui ./convi_ui
COPY --from=frontend --chown=conviflow-ui:conviflow-ui /build/dist ./dist

ENV CONVIFLOW_UI_FRONTEND_DIST=/app/dist

USER conviflow-ui
EXPOSE 3003

ENTRYPOINT ["python", "-m", "convi_ui"]
