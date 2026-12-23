"""Tools the model can call. Add one with @tool and a JSON schema; it is offered to the model automatically."""

from __future__ import annotations

import ast
import json
import math
import operator
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    fn: Callable[..., str]
    enabled: Callable[[], bool] = lambda: True

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, parameters: dict, enabled: Callable[[], bool] | None = None):
    def wrap(fn):
        REGISTRY[name] = Tool(name, description, parameters, fn, enabled or (lambda: True))
        return fn

    return wrap


def schemas() -> list[dict]:
    return [t.schema() for t in REGISTRY.values() if t.enabled()]


def run(name: str, arguments: dict) -> str:
    t = REGISTRY.get(name)
    if t is None or not t.enabled():
        return json.dumps({"error": f"unknown tool {name}"})
    try:
        return t.fn(**arguments)
    except Exception as e:  # a tool must never crash the chat; the model sees the error and can recover
        return json.dumps({"error": f"{type(e).__name__}: {e}"})


# ---- calculator: evaluates arithmetic with the AST, never eval() ----
_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_FUNCS = {n: getattr(math, n) for n in ("sqrt", "log", "log10", "log2", "exp", "sin", "cos", "tan", "floor", "ceil", "factorial")}
_FUNCS.update(abs=abs, round=round)
_CONSTS = {"pi": math.pi, "e": math.e}


def safe_eval(expr: str) -> float:
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 1000:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Name) and node.id in _CONSTS:
            return _CONSTS[node.id]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ValueError(f"unsupported expression: {ast.dump(node)[:60]}")

    if len(expr) > 200:
        raise ValueError("expression too long")
    return ev(ast.parse(expr.replace("^", "**"), mode="eval"))


@tool(
    "calculator",
    "Evaluate an arithmetic expression exactly. Supports + - * / // % **, parentheses, sqrt, log, sin, cos, pi, e.",
    {"type": "object", "properties": {"expression": {"type": "string", "description": "e.g. (12.5*4)/3 or sqrt(2)"}}, "required": ["expression"]},
)
def calculator(expression: str) -> str:
    return json.dumps({"expression": expression, "result": safe_eval(expression)})


@tool(
    "get_current_time",
    "Get the current date and time in an IANA time zone.",
    {"type": "object", "properties": {"timezone": {"type": "string", "description": "e.g. Asia/Kolkata, UTC, America/New_York"}}},
)
def get_current_time(timezone: str = "Asia/Kolkata") -> str:
    try:
        tz = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return json.dumps({"error": f"unknown time zone {timezone}"})
    now = datetime.now(tz)
    return json.dumps({"timezone": timezone, "iso": now.isoformat(timespec="seconds"), "weekday": now.strftime("%A")})


@tool(
    "web_search",
    "Search the web for recent information. Returns titles, URLs and short snippets.",
    {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    enabled=lambda: bool(os.getenv("TAVILY_API_KEY")),
)
def web_search(query: str) -> str:
    r = httpx.post(
        "https://api.tavily.com/search",
        json={"query": query, "max_results": 5},
        headers={"Authorization": f"Bearer {os.getenv('TAVILY_API_KEY')}"},
        timeout=20,
    )
    r.raise_for_status()
    results = [{"title": x.get("title"), "url": x.get("url"), "snippet": (x.get("content") or "")[:300]} for x in r.json().get("results", [])]
    return json.dumps({"query": query, "results": results})
