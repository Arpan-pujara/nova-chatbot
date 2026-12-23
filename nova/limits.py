"""Abuse and cost limits for the public web demo, so one visitor can't run up the bill."""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date


@dataclass
class VisitorQuota:
    """Per browser session. Lives in the visitor's Gradio state and disappears with it."""

    messages: int = 0
    recent: deque = field(default_factory=deque)  # timestamps of the last minute's messages


class Limits:
    def __init__(
        self,
        per_session: int | None = None,
        per_minute: int | None = None,
        daily_budget_usd: float | None = None,
    ):
        self.per_session = per_session if per_session is not None else int(os.getenv("NOVA_MAX_MESSAGES_PER_SESSION", "30"))
        self.per_minute = per_minute if per_minute is not None else int(os.getenv("NOVA_MAX_MESSAGES_PER_MINUTE", "6"))
        self.daily_budget_usd = daily_budget_usd if daily_budget_usd is not None else float(os.getenv("NOVA_DAILY_BUDGET_USD", "1.00"))
        self._lock = threading.Lock()
        self._day = date.today()
        self._spent = 0.0

    def _roll_day(self) -> None:
        if date.today() != self._day:
            self._day, self._spent = date.today(), 0.0

    def check(self, quota: VisitorQuota, now: float | None = None) -> str | None:
        """Returns a friendly reason if this message should be refused, else None (and counts the message)."""
        now = time.time() if now is None else now
        with self._lock:
            self._roll_day()
            if self._spent >= self.daily_budget_usd:
                return "Nova has reached today's demo budget. Please come back tomorrow."
        if quota.messages >= self.per_session:
            return f"This demo allows {self.per_session} messages per visit. Refresh the page to start again."
        while quota.recent and now - quota.recent[0] > 60:
            quota.recent.popleft()
        if len(quota.recent) >= self.per_minute:
            return "You're sending messages quickly. Please wait a few seconds and try again."
        quota.messages += 1
        quota.recent.append(now)
        return None

    def record_cost(self, usd: float) -> None:
        with self._lock:
            self._roll_day()
            self._spent += usd

    @property
    def spent_today(self) -> float:
        with self._lock:
            self._roll_day()
            return self._spent
