import pytest

from nova.chat import ChatEngine
from nova.config import MODELS, Settings
from nova.llm import StreamEvent, Usage
from nova.store import Store


class FakeLLM:
    """Plays back scripted replies. Each script is a list of StreamEvents for one model call."""

    def __init__(self, scripts=None, summary="- user likes Python"):
        self.scripts = list(scripts or [])
        self.summary = summary
        self.calls = []

    def stream(self, messages, model_key, tools=None):
        self.calls.append({"messages": messages, "model": model_key, "tools": tools})
        script = self.scripts.pop(0) if self.scripts else text_reply("ok")
        yield from script

    def complete(self, messages, model_key):
        return self.summary


def text_reply(text, model="gpt-oss-120b", usage=(10, 5)):
    events = [StreamEvent("model", MODELS[model])]
    events += [StreamEvent("text", w) for w in text.split(" ") if w]
    events.append(StreamEvent("done", Usage(*usage) if usage else Usage(estimated=True)))
    return events


def tool_reply(name, arguments, call_id="call_1"):
    return [
        StreamEvent("model", MODELS["gpt-oss-120b"]),
        StreamEvent("tool_calls", [{"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}]),
        StreamEvent("done", Usage(20, 8)),
    ]


@pytest.fixture
def make_engine(tmp_path):
    def make(scripts=None, **overrides):
        settings = Settings(db_path=":memory:", metrics_path=str(tmp_path / "metrics.jsonl"))
        for k, v in overrides.items():
            setattr(settings, k, v)
        llm = FakeLLM(scripts)
        return ChatEngine(settings, Store(":memory:"), llm), llm

    return make
