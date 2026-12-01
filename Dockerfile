# Developed By Ernest Manamela
FROM python:3.11.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN groupadd --system --gid 10001 conviflow \
    && useradd --system --uid 10001 --gid conviflow --home-dir /app conviflow

WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY --chown=conviflow:conviflow conviflow/ ./conviflow/
COPY --chown=conviflow:conviflow config/convi-flow.example.yaml ./config/convi-flow.yaml

USER conviflow
EXPOSE 8091

ENTRYPOINT ["python", "-m", "conviflow"]
CMD ["--config", "/app/config/convi-flow.yaml"]
