FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY nexa ./nexa
RUN uv sync --locked --no-dev
ENV NEXA_HOST=0.0.0.0 NEXA_PORT=7860 NEXA_DB_PATH=/app/data/nexa.db NEXA_METRICS_PATH=/app/data/metrics.jsonl
EXPOSE 7860
VOLUME ["/app/data"]
CMD ["uv", "run", "--no-dev", "nexa-ui"]
