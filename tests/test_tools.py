import json

import pytest

from nexa import tools


@pytest.mark.parametrize("expr,expected", [("2+3*4", 14), ("(1+2)**2", 9), ("2^10", 1024), ("sqrt(16)", 4), ("-3+abs(-5)", 2)])
def test_calculator(expr, expected):
    assert json.loads(tools.calculator(expr))["result"] == pytest.approx(expected)


@pytest.mark.parametrize("expr", ["__import__('os').system('ls')", "open('x')", "2**100000", "a+1"])
def test_calculator_rejects_unsafe(expr):
    assert "error" in json.loads(tools.run("calculator", {"expression": expr}))


def test_time_tool():
    out = json.loads(tools.run("get_current_time", {"timezone": "Asia/Kolkata"}))
    assert out["timezone"] == "Asia/Kolkata" and "T" in out["iso"]
    assert "error" in json.loads(tools.run("get_current_time", {"timezone": "Mars/Base"}))


def test_unknown_tool():
    assert "error" in json.loads(tools.run("nope", {}))


def test_web_search_hidden_without_key(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    names = [s["function"]["name"] for s in tools.schemas()]
    assert "web_search" not in names and "calculator" in names
