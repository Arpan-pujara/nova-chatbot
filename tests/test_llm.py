from types import SimpleNamespace as NS

from nova.config import Settings
from nova.llm import LLMClient, extract_usage


def test_usage_openai_style():
    u = extract_usage(NS(usage=NS(prompt_tokens=12, completion_tokens=3), choices=[]))
    assert (u.input_tokens, u.output_tokens) == (12, 3)


def test_usage_groq_style():
    chunk = NS(usage=None, x_groq={"usage": {"prompt_tokens": 7, "completion_tokens": 2}}, choices=[])
    u = extract_usage(chunk)
    assert (u.input_tokens, u.output_tokens) == (7, 2)


def test_no_usage():
    assert extract_usage(NS(usage=None, choices=[])) is None


def _chunk(content=None, usage=None):
    choices = [NS(delta=NS(content=content, tool_calls=None))] if content is not None else []
    return NS(choices=choices, usage=usage)


def test_stream_handles_empty_final_chunk(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    client = LLMClient(Settings(fallbacks=[]))
    chunks = [_chunk("Hel"), _chunk("lo"), _chunk(usage=NS(prompt_tokens=5, completion_tokens=2))]
    fake = NS(chat=NS(completions=NS(create=lambda **kw: iter(chunks))))
    monkeypatch.setattr(client, "_client", lambda model: fake)
    events = list(client.stream([{"role": "user", "content": "hi"}], "gpt-oss-120b"))
    assert "".join(e.data for e in events if e.kind == "text") == "Hello"
    assert events[-1].kind == "done" and events[-1].data.input_tokens == 5


def test_fallback_to_next_model(monkeypatch):
    import httpx
    import openai

    monkeypatch.setenv("GROQ_API_KEY", "test")
    client = LLMClient(Settings(fallbacks=["gpt-oss-20b"]))
    req = httpx.Request("POST", "https://x")

    def create(**kw):
        if kw["model"] == "openai/gpt-oss-120b":
            raise openai.RateLimitError("slow down", response=httpx.Response(429, request=req), body=None)
        return iter([_chunk("ok"), _chunk(usage=NS(prompt_tokens=1, completion_tokens=1))])

    monkeypatch.setattr(client, "_client", lambda model: NS(chat=NS(completions=NS(create=create))))
    events = list(client.stream([{"role": "user", "content": "hi"}], "gpt-oss-120b"))
    assert next(e for e in events if e.kind == "model").data.key == "gpt-oss-20b"
