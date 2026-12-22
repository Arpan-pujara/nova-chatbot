"""One streaming interface over every OpenAI-compatible provider (Groq, OpenAI, Ollama), with retries and fallback."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import openai
from openai import OpenAI

from .config import MODELS, PROVIDERS, Model, Settings

# Errors worth moving to the next model for. Bad requests (400) are our fault and are raised instead.
FALLBACK_ERRORS = (
    openai.RateLimitError,
    openai.APIConnectionError,
    openai.APITimeoutError,
    openai.InternalServerError,
    openai.AuthenticationError,
    openai.PermissionDeniedError,
    openai.NotFoundError,
)


class NoProviderAvailable(RuntimeError):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    estimated: bool = False


@dataclass
class StreamEvent:
    """kind: 'text' (data=str), 'tool_calls' (data=list[dict]), 'model' (data=Model), 'done' (data=Usage)."""

    kind: str
    data: object = None


@dataclass
class _ToolCallBuffer:
    calls: dict[int, dict] = field(default_factory=dict)

    def add(self, deltas) -> None:
        for d in deltas or []:
            slot = self.calls.setdefault(d.index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
            if d.id:
                slot["id"] = d.id
            if d.function:
                if d.function.name:
                    slot["function"]["name"] += d.function.name
                if d.function.arguments:
                    slot["function"]["arguments"] += d.function.arguments

    def result(self) -> list[dict]:
        return [self.calls[i] for i in sorted(self.calls)]


def _read(obj, key):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def extract_usage(chunk) -> Usage | None:
    """OpenAI puts usage on chunk.usage; Groq puts it on chunk.x_groq.usage. Handle both."""
    usage = _read(chunk, "usage") or _read(_read(chunk, "x_groq"), "usage")
    if usage is None:
        extra = getattr(chunk, "model_extra", None) or {}
        usage = _read(extra.get("x_groq"), "usage")
    if usage is None:
        return None
    return Usage(int(_read(usage, "prompt_tokens") or 0), int(_read(usage, "completion_tokens") or 0))


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._clients: dict[str, OpenAI] = {}

    def available(self, model: Model) -> bool:
        provider = PROVIDERS[model.provider]
        if provider.api_key_env is None:
            return os.getenv("NEXA_ENABLE_OLLAMA", "false").lower() == "true"
        return bool(os.getenv(provider.api_key_env))

    def _client(self, model: Model) -> OpenAI:
        if model.provider not in self._clients:
            p = PROVIDERS[model.provider]
            self._clients[model.provider] = OpenAI(
                api_key=os.getenv(p.api_key_env) if p.api_key_env else "ollama",
                base_url=p.base_url,
                timeout=self.settings.request_timeout,
                max_retries=self.settings.max_retries,  # SDK retries 429/5xx with exponential backoff
            )
        return self._clients[model.provider]

    def candidates(self, model_key: str) -> list[Model]:
        keys = [model_key] + [k for k in self.settings.fallbacks if k != model_key]
        return [MODELS[k] for k in keys if k in MODELS and self.available(MODELS[k])]

    def stream(self, messages: list[dict], model_key: str, tools: list[dict] | None = None) -> Iterator[StreamEvent]:
        """Stream one completion. Falls back to the next model only if nothing has been streamed yet."""
        candidates = self.candidates(model_key)
        if not candidates:
            raise NoProviderAvailable("No model is available. Set GROQ_API_KEY (or OPENAI_API_KEY) in .env.")
        last_error: Exception | None = None
        for model in candidates:
            started = False
            try:
                for event in self._stream_one(model, messages, tools):
                    started = True
                    yield event
                return
            except FALLBACK_ERRORS as e:
                if started:
                    raise
                last_error = e
                continue
        raise NoProviderAvailable(f"All models failed. Last error: {last_error}") from last_error

    def _stream_one(self, model: Model, messages: list[dict], tools: list[dict] | None) -> Iterator[StreamEvent]:
        kwargs = dict(
            model=model.model_id,
            messages=messages,
            temperature=self.settings.temperature,
            stream=True,
            stream_options={"include_usage": True},
        )
        if tools and model.supports_tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        stream = self._client(model).chat.completions.create(**kwargs)

        yield StreamEvent("model", model)
        buffer = _ToolCallBuffer()
        usage: Usage | None = None
        for chunk in stream:
            usage = extract_usage(chunk) or usage
            if not chunk.choices:  # the final usage-only chunk has an empty choices list
                continue
            delta = chunk.choices[0].delta
            if delta is None:
                continue
            if delta.content:
                yield StreamEvent("text", delta.content)
            if delta.tool_calls:
                buffer.add(delta.tool_calls)
        calls = buffer.result()
        if calls:
            yield StreamEvent("tool_calls", calls)
        yield StreamEvent("done", usage or Usage(estimated=True))

    def complete(self, messages: list[dict], model_key: str) -> str:
        """Non-streaming helper (used for summaries)."""
        text = []
        for event in self.stream(messages, model_key):
            if event.kind == "text":
                text.append(event.data)
        return "".join(text).strip()


def parse_arguments(raw: str) -> dict:
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def now() -> float:
    return time.perf_counter()
