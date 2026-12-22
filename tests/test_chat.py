import json

from conftest import text_reply, tool_reply


def kinds(events):
    return [e.kind for e in events]


def test_streams_text_and_reports_cost(make_engine):
    engine, _ = make_engine([text_reply("Hello Arpan", usage=(1_000_000, 1_000_000))])
    events = list(engine.send("hi"))
    assert "".join(e.data for e in events if e.kind == "text") == "HelloArpan"
    done = events[-1].data
    assert done.input_tokens == 1_000_000
    assert abs(done.cost_usd - (0.33 + 0.71)) < 1e-9  # gpt-oss-120b prices from config
    assert engine.history()[-1]["role"] == "assistant"


def test_tool_loop(make_engine):
    engine, llm = make_engine([tool_reply("calculator", '{"expression": "17.5/100*2340"}'), text_reply("It is 409.5")])
    events = list(engine.send("what is 17.5% of 2340?"))
    tool = next(e for e in events if e.kind == "tool")
    assert json.loads(tool.data["result"])["result"] == 409.5
    assert events[-1].data.tool_calls == ["calculator"] and events[-1].data.llm_calls == 2
    second = llm.calls[1]["messages"]
    assert second[-1]["role"] == "tool" and second[-2]["tool_calls"]  # tool result follows its call


def test_estimates_usage_when_provider_sends_none(make_engine):
    engine, _ = make_engine([text_reply("some answer here", usage=None)])
    done = list(engine.send("hi"))[-1].data
    assert done.usage_estimated and done.input_tokens > 0 and done.output_tokens > 0


def test_pii_masked_before_model(make_engine):
    engine, llm = make_engine()
    events = list(engine.send("my email is a.b@example.com"))
    assert "notice" in kinds(events)
    assert "[EMAIL]" in llm.calls[0]["messages"][-1]["content"]


def test_rejects_too_long_input(make_engine):
    engine, llm = make_engine(max_input_tokens=5)
    events = list(engine.send("this message is definitely longer than five tokens in total"))
    assert kinds(events) == ["error"] and not llm.calls


def test_summarizes_and_persists(make_engine):
    engine, _ = make_engine(context_budget=400)
    for i in range(6):
        list(engine.send(f"message {i} " + "words " * 60))
    assert engine.memory.summary
    sid = engine.session_id
    engine.new_session()
    assert engine.load_session(sid)
    assert engine.memory.summary  # summary and cut point restored from SQLite
    assert len(engine.history()) == 12  # full transcript still stored


def test_fallback_flag(make_engine):
    engine, _ = make_engine([text_reply("hi", model="gpt-oss-20b")])
    assert list(engine.send("hello"))[-1].data.fallback_used
