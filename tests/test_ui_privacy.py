from types import SimpleNamespace

import pytest

pytest.importorskip("gradio")

from nova import ui  # noqa: E402


def test_each_tab_gets_its_own_chat_and_closing_erases_it():
    a, b = SimpleNamespace(session_hash="tab-a"), SimpleNamespace(session_hash="tab-b")
    va, vb = ui.visitor_for(a), ui.visitor_for(b)
    assert va is not vb and va.engine.store is not vb.engine.store
    assert ui.visitor_for(a) is va  # same tab, same chat
    assert va.engine.settings.db_path == ":memory:" and va.engine.metrics_log.path is None  # nothing on disk
    ui.forget(a)
    assert "tab-a" not in ui._VISITORS and ui.visitor_for(a) is not va  # reopened tab starts fresh
    ui.forget(a)
    ui.forget(b)


def test_idle_tabs_are_swept(monkeypatch):
    v = ui.visitor_for(SimpleNamespace(session_hash="idle"))
    v.last_seen -= ui.IDLE_TTL_SECONDS + 1
    ui.visitor_for(SimpleNamespace(session_hash="other"))
    assert "idle" not in ui._VISITORS
    ui.forget(SimpleNamespace(session_hash="other"))


def test_pick_example_returns_the_prompt_text():
    from types import SimpleNamespace

    from nova.ui import pick_example

    assert pick_example(SimpleNamespace(value={"text": "Explain RAG in 3 lines"})) == "Explain RAG in 3 lines"
    assert pick_example(SimpleNamespace(value="plain")) == "plain"
