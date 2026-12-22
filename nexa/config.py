"""Models, providers and runtime settings. Everything tunable lives here or in environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str | None  # None = the official OpenAI endpoint
    api_key_env: str | None  # None = no key needed (local Ollama)


PROVIDERS: dict[str, Provider] = {
    "groq": Provider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "openai": Provider("openai", None, "OPENAI_API_KEY"),
    "ollama": Provider("ollama", os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"), None),
}


@dataclass(frozen=True)
class Model:
    key: str  # short name used in the CLI / UI
    provider: str
    model_id: str  # the provider's model name
    context_window: int
    input_price: float  # USD per 1M input tokens
    output_price: float  # USD per 1M output tokens
    encoding: str  # tiktoken encoding used for local estimates
    supports_tools: bool = True


# Prices change: check each provider's pricing page and update these numbers.
# Groq GPT-OSS prices as listed on groq.com/pricing from Dec 1, 2026.
MODELS: dict[str, Model] = {
    m.key: m
    for m in [
        Model("gpt-oss-120b", "groq", "openai/gpt-oss-120b", 131_072, 0.33, 0.71, "o200k_harmony"),
        Model("gpt-oss-20b", "groq", "openai/gpt-oss-20b", 131_072, 0.17, 0.36, "o200k_harmony"),
        Model("llama-3.1-8b", "groq", "llama-3.1-8b-instant", 131_072, 0.05, 0.08, "cl100k_base"),
        Model("gpt-4o-mini", "openai", "gpt-4o-mini", 128_000, 0.15, 0.60, "o200k_base"),
        Model("ollama-llama3.2", "ollama", "llama3.2", 128_000, 0.0, 0.0, "cl100k_base"),
    ]
}

DEFAULT_SYSTEM_PROMPT = (
    "You are Nexa, a friendly and helpful AI assistant built by Phanova. "
    "Answer clearly and concisely. Use the available tools when they help: the calculator for arithmetic, "
    "the clock for dates and times, and web search for recent facts. If you are not sure, say so."
)


def _env_list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


@dataclass
class Settings:
    model: str = field(default_factory=lambda: os.getenv("NEXA_MODEL", "gpt-oss-120b"))
    # Tried in order when the main model fails (rate limit, outage, missing key).
    fallbacks: list[str] = field(default_factory=lambda: _env_list("NEXA_FALLBACKS", "gpt-oss-20b,gpt-4o-mini,ollama-llama3.2"))
    system_prompt: str = field(default_factory=lambda: os.getenv("NEXA_SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT))
    # Context engineering: the conversation sent to the model is kept under this many tokens.
    context_budget: int = int(os.getenv("NEXA_CONTEXT_BUDGET", "6000"))
    max_input_tokens: int = int(os.getenv("NEXA_MAX_INPUT_TOKENS", "4096"))
    session_token_limit: int = int(os.getenv("NEXA_SESSION_TOKEN_LIMIT", "200000"))
    max_tool_rounds: int = int(os.getenv("NEXA_MAX_TOOL_ROUNDS", "4"))
    temperature: float = float(os.getenv("NEXA_TEMPERATURE", "0.6"))
    mask_pii: bool = os.getenv("NEXA_MASK_PII", "true").lower() == "true"
    enable_tools: bool = os.getenv("NEXA_ENABLE_TOOLS", "true").lower() == "true"
    db_path: str = os.getenv("NEXA_DB_PATH", "data/nexa.db")
    metrics_path: str = os.getenv("NEXA_METRICS_PATH", "data/metrics.jsonl")
    request_timeout: float = float(os.getenv("NEXA_REQUEST_TIMEOUT", "60"))
    max_retries: int = int(os.getenv("NEXA_MAX_RETRIES", "2"))

    def model_info(self, key: str | None = None) -> Model:
        k = key or self.model
        if k not in MODELS:
            raise ValueError(f"Unknown model '{k}'. Known: {', '.join(MODELS)}")
        return MODELS[k]


def cost_usd(model: Model, input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * model.input_price + output_tokens * model.output_price) / 1_000_000
