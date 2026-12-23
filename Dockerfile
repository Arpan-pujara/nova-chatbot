FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY nova ./nova
RUN uv sync --locked --no-dev
ENV NOVA_HOST=0.0.0.0 NOVA_PORT=7860 NOVA_DB_PATH=/app/data/nova.db NOVA_METRICS_PATH=/app/data/metrics.jsonl
EXPOSE 7860
VOLUME ["/app/data"]
CMD ["uv", "run", "--no-dev", "nova-ui"]
