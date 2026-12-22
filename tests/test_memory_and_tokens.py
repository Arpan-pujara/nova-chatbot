from nexa.memory import Memory
from nexa.tokens import count_messages, count_text, get_encoding


def test_tiktoken_counts():
    assert count_text("hello world") > 0
    assert get_encoding("o200k_harmony") is not None  # falls back to o200k_base on older tiktoken
    assert count_messages([{"role": "user", "content": "hi"}]) > count_text("hi")


def _fill(mem, turns):
    for i in range(turns):
        mem.add({"role": "user", "content": f"question {i} " + "lorem ipsum " * 40})
        mem.add({"role": "assistant", "content": f"answer {i} " + "dolor sit " * 40})


def test_compaction_keeps_one_summary_and_whole_turns():
    mem = Memory("You are Nexa.", budget=600)
    _fill(mem, 8)
    assert mem.needs_compaction()
    folded = mem.compact(lambda transcript: "- summary v1")
    assert folded and mem.summary == "- summary v1"
    assert mem.messages[0]["role"] == "user"  # never starts mid-turn
    assert sum(1 for m in mem.build() if m["role"] == "system") == 2  # system prompt + ONE summary
    assert mem.tokens() <= 600

    _fill(mem, 8)
    seen = {}
    mem.compact(lambda t: seen.setdefault("t", t) and "- summary v2")
    assert "summary v1" in seen["t"][1]["content"]  # old summary is merged, not stacked
    assert sum(1 for m in mem.build() if m["role"] == "system") == 2


def test_latest_turn_always_kept():
    mem = Memory("sys", budget=10)
    _fill(mem, 1)
    assert mem.compact(lambda t: "s") == []
    assert len(mem.messages) == 2


def test_private_keys_not_sent():
    mem = Memory("sys", budget=1000)
    mem.add({"role": "user", "content": "hi", "_id": 3})
    assert all("_id" not in m for m in mem.build())
