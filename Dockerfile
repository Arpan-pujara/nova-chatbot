FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY nova ./nova
# Precompile bytecode at build time so the app starts fast on small CPUs.
RUN uv sync --locked --no-dev --compile-bytecode
# Bake tiktoken's vocabulary into the image so the first message after a wake-up doesn't download it.
ENV TIKTOKEN_CACHE_DIR=/app/.tiktoken
RUN /app/.venv/bin/python -c "import tiktoken; tiktoken.get_encoding('o200k_base')" \
 && (/app/.venv/bin/python -c "import tiktoken; tiktoken.get_encoding('o200k_harmony')" || true)
# The port comes from $PORT (set by Render and similar hosts), else 7860.
ENV NOVA_HOST=0.0.0.0 GRADIO_ANALYTICS_ENABLED=False NOVA_DB_PATH=/app/data/nova.db NOVA_METRICS_PATH=/app/data/metrics.jsonl
EXPOSE 7860
VOLUME ["/app/data"]
# Run the installed app directly: `uv run` would re-sync and reinstall on every start.
CMD ["/app/.venv/bin/nova-ui"]
