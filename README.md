# Nova

**A production-style LLM chatbot** from [Phanova](https://www.phanova.in), an AI studio by Arpan Pujara.

![CI](https://github.com/Arpan-pujara/nova-chatbot/actions/workflows/ci.yml/badge.svg)

Nova began as project 1 (a chatbot) of an AI-engineering course. I then rebuilt it the way a chatbot has to work in production: it stays within a token budget, survives provider outages, calls tools, remembers chats across restarts in the terminal version (the web UI keeps nothing) and shows you what every turn cost.

It runs on [Groq](https://groq.com) (`openai/gpt-oss-120b` by default) through the OpenAI SDK. Any OpenAI-compatible provider plugs in the same way (OpenAI, Ollama).

![Nova web UI](docs/screenshot.png)

## Features

| Area | What it does |
|---|---|
| **Streaming** | Streams tokens to the CLI and the web UI. Reads real token usage from the stream (`stream_options.include_usage`), including Groq's `x_groq.usage`, and handles the final chunk, whose `choices` list is empty. |
| **Token counting** | Uses `tiktoken` (`o200k_harmony` for gpt-oss, `o200k_base`/`cl100k_base` for others). Falls back to the provider's own counts and to a local estimate when a provider sends none. |
| **Context memory** | Keeps the prompt under a token budget. Old turns are folded into **one rolling summary**, so summaries don't pile up, and a question is never separated from its answer. The summary and its cut point are saved, so a reloaded chat picks up where it left off. |
| **Tool calling** | Streams tool calls and loops until the answer is done, with a cap on rounds. Tools: a safe AST calculator (never `eval`), the current time in any time zone, and optional web search (Tavily). Add a tool with one decorator. |
| **Reliability** | Retries with exponential backoff, and falls back across models and providers (Groq 120B → Groq 20B → OpenAI → local Ollama) on rate limits or outages. A fallback happens only before the first token, so you never see half an answer from two models. |
| **Guardrails** | Masks emails, phone numbers, PAN, Aadhaar and card numbers (Luhn-checked) before text leaves your machine. Flags prompt-injection attempts and reinforces the system prompt. |
| **Observability** | Logs per-turn TTFT, tokens per second, input and output tokens, cost, tools used, fallbacks and summaries to `data/metrics.jsonl`. |
| **Privacy (web UI)** | Each browser tab gets its own chat, held only in server memory. Nothing goes to a database or to disk, and the chat is erased the moment the tab is closed or refreshed (or after 30 minutes idle). No share button. |
| **Cost and abuse limits** | Per-visitor message caps (per visit and per minute) and a shared daily spending budget, so a public demo can't run up a bill. |
| **Persistence (CLI only)** | The terminal app saves your own chats in a local SQLite file. Resume any of them with `/load`. |
| **Interfaces** | A CLI with slash commands, and a Gradio web UI that shows tool calls, live context use and cost. |
| **Engineering** | 30+ pytest tests with a mocked LLM (no API key needed), ruff, GitHub Actions CI, Docker, and config through environment variables. |

## Architecture

```mermaid
flowchart LR
    U[CLI / Gradio UI] --> E[ChatEngine]
    E --> G[Guardrails<br/>PII mask, injection check]
    E --> M[Memory<br/>token budget + rolling summary]
    E --> L[LLMClient<br/>stream, retry, fallback]
    L --> P1[Groq]
    L --> P2[OpenAI]
    L --> P3[Ollama]
    E --> T[Tools<br/>calculator, time, web search]
    E --> S[(SQLite<br/>sessions + messages)]
    E --> X[metrics.jsonl]
```

```
nova/
  config.py      models, prices, context windows, settings from env
  tokens.py      tiktoken counting
  llm.py         multi-provider streaming client with retries and fallback
  memory.py      token-budget memory with one rolling summary
  tools.py       tool registry + safe calculator, clock, web search
  guardrails.py  PII masking and prompt-injection heuristics
  store.py       SQLite sessions and messages
  metrics.py     per-turn metrics
  chat.py        the engine that ties it together (used by both interfaces)
  cli.py         terminal chat
  ui.py          Gradio app (private, in-memory sessions)
  limits.py      per-visitor and daily cost limits for the public demo
  theme.py       Phanova theme for the UI (light and dark)
tests/           pytest suite with a fake LLM
```

## Quick start

```bash
git clone https://github.com/<your-github-username>/nova-chat.git
cd nova-chat
cp .env.example .env        # add your GROQ_API_KEY (free at console.groq.com)
uv sync

uv run nova                  # terminal chat
uv run nova-ui               # web UI at http://localhost:7860
```

With Docker:

```bash
docker build -t nova .
docker run --env-file .env -p 7860:7860 -v nova-data:/app/data nova
```

### CLI commands

`/new` · `/history` · `/load <id>` · `/model [name]` · `/system <prompt>` · `/stats` · `/summary` · `/help` · `/quit`

## Configuration

Everything is set by environment variables; see [.env.example](.env.example). The main ones:

| Variable | Default | Purpose |
|---|---|---|
| `NOVA_MODEL` | `gpt-oss-120b` | Main model (see `MODELS` in `nova/config.py`) |
| `NOVA_FALLBACKS` | `gpt-oss-20b,gpt-4o-mini,ollama-llama3.2` | Tried in order; skipped if their key is missing |
| `NOVA_CONTEXT_BUDGET` | `6000` | Max tokens sent per request before older turns are summarized |
| `NOVA_MAX_INPUT_TOKENS` | `4096` | Longest single message accepted |
| `NOVA_MASK_PII` | `true` | Mask personal data before sending |
| `NOVA_REPO_URL` | unset | Shows a "Source" link in the UI header |
| `NOVA_MAX_MESSAGES_PER_SESSION` | `30` | Messages a visitor can send per visit |
| `NOVA_MAX_MESSAGES_PER_MINUTE` | `6` | Short-term rate limit per visitor |
| `NOVA_DAILY_BUDGET_USD` | `1.00` | Demo stops answering for the day after this much spend |
| `NOVA_IDLE_TTL_SECONDS` | `1800` | An idle open tab's chat is erased after this |
| `TAVILY_API_KEY` | unset | Turns on the `web_search` tool |

Prices per 1M tokens live in `nova/config.py`. Providers change them, so check [groq.com/pricing](https://groq.com/pricing) and update the numbers there.

## Tests

```bash
uv run pytest -q
uv run ruff check .
```

The suite never calls a real API. A scripted fake LLM tests the streaming, tool loop, fallback, usage parsing, summarization, persistence and guardrails.

## Course roadmap

This repo is project 1 of 10. The later projects (classifier, embeddings, RAG, agents, structured output, memory, middleware, LangGraph, multi-agent) will build on this engine.

## About Phanova

Phanova is my personal AI studio: small AI products built in the open and free to try. Nova is its assistant. Next, Nova learns to answer questions about my work, AI concepts and AWS using retrieval (RAG) over my own documents.

## License

MIT
