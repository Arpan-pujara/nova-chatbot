"""Conversation memory kept under a token budget.

Old turns are folded into ONE rolling summary instead of being dropped, and a turn (the user message plus
everything the assistant and tools did in reply) is never split, so a question is never kept without its answer.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .tokens import count_messages

SUMMARY_PROMPT = (
    "You maintain the long-term memory of a chat between a user and an assistant called Nexa. "
    "Merge the existing summary with the new conversation turns into one updated summary. Keep facts about the user "
    "(name, preferences, goals), decisions made, open questions and anything the assistant promised. "
    "Drop small talk. Write at most 200 words in short bullet points."
)


def public(message: dict) -> dict:
    """Strip private keys (like _id) before a message goes to an API."""
    return {k: v for k, v in message.items() if not k.startswith("_")}


@dataclass
class Memory:
    system_prompt: str
    budget: int
    encoding: str = "o200k_base"
    summary: str = ""
    messages: list[dict] = field(default_factory=list)

    def add(self, message: dict) -> None:
        self.messages.append(message)

    def head(self) -> list[dict]:
        head = [{"role": "system", "content": self.system_prompt}]
        if self.summary:
            head.append({"role": "system", "content": f"Summary of the earlier conversation:\n{self.summary}"})
        return head

    def build(self) -> list[dict]:
        return self.head() + [public(m) for m in self.messages]

    def tokens(self) -> int:
        return count_messages(self.build(), self.encoding)

    def turns(self) -> list[list[dict]]:
        turns: list[list[dict]] = []
        for m in self.messages:
            if m["role"] == "user" or not turns:
                turns.append([])
            turns[-1].append(m)
        return turns

    def needs_compaction(self) -> bool:
        return self.tokens() > self.budget

    def compact(self, summarize: Callable[[list[dict]], str], keep_ratio: float = 0.5) -> list[dict]:
        """Fold the oldest turns into the summary until the context is under keep_ratio * budget.

        Always keeps the latest turn. Returns the messages that were folded (so callers can persist the cut point).
        """
        turns = self.turns()
        target = int(self.budget * keep_ratio)
        folded: list[dict] = []
        while len(turns) > 1:
            remaining = [m for t in turns for m in t]
            if count_messages(self.head() + [public(m) for m in remaining], self.encoding) <= target:
                break
            folded.extend(turns.pop(0))
        if not folded:
            return []
        transcript = [{"role": "system", "content": SUMMARY_PROMPT}]
        if self.summary:
            transcript.append({"role": "user", "content": f"Existing summary:\n{self.summary}"})
        lines = []
        for m in folded:
            if m["role"] == "tool":
                lines.append(f"[tool {m.get('name', '')} result]: {m.get('content', '')}")
            elif m.get("content"):
                lines.append(f"{m['role']}: {m['content']}")
        transcript.append({"role": "user", "content": "New turns:\n" + "\n".join(lines)})
        self.summary = summarize(transcript) or self.summary
        self.messages = [m for t in turns for m in t]
        return folded
