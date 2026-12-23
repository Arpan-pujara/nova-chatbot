"""Per-turn observability: latency, time to first token, throughput, tokens and cost, appended to a JSONL log."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class TurnMetrics:
    session_id: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    ttft_ms: float | None = None  # time to first token
    latency_ms: float = 0.0
    tokens_per_sec: float | None = None
    llm_calls: int = 0
    tool_calls: list[str] = field(default_factory=list)
    fallback_used: bool = False
    usage_estimated: bool = False
    pii_masked: dict = field(default_factory=dict)
    injection_flags: list[str] = field(default_factory=list)
    summarized: bool = False
    ts: float = field(default_factory=time.time)

    def line(self) -> str:
        parts = [f"{self.input_tokens} in / {self.output_tokens} out", f"${self.cost_usd:.6f}"]
        if self.ttft_ms is not None:
            parts.append(f"TTFT {self.ttft_ms:.0f} ms")
        if self.tokens_per_sec:
            parts.append(f"{self.tokens_per_sec:.0f} tok/s")
        if self.tool_calls:
            parts.append("tools: " + ", ".join(self.tool_calls))
        if self.fallback_used:
            parts.append(f"fallback → {self.model}")
        if self.usage_estimated:
            parts.append("tokens estimated")
        return " · ".join(parts)


class MetricsLog:
    def __init__(self, path: str | None):
        self.path = Path(path) if path else None
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, m: TurnMetrics) -> None:
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(m)) + "\n")
