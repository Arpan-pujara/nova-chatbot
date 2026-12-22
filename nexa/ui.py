"""Gradio web UI. Run: uv run nexa-ui  (then open http://localhost:7860)"""

from __future__ import annotations

import json
import os

import gradio as gr

from .chat import ChatEngine
from .config import MODELS, Settings
from .store import Store

_store = Store(Settings().db_path)  # one shared DB; each browser tab gets its own engine/session


def _engine() -> ChatEngine:
    return ChatEngine(store=_store)


def _stats_md(engine: ChatEngine, last: str = "") -> str:
    s = engine.stats()
    used = s["context_tokens"] / max(1, s["context_budget"])
    md = (
        f"**Model** `{s['model']}`  \n"
        f"**Context** {s['context_tokens']:,} / {s['context_budget']:,} tokens ({used:.0%})"
        f"{' · summary active' if s['has_summary'] else ''}  \n"
        f"**This chat** {s['session_tokens']:,} tokens · ${s['session_cost_usd']:.6f}  \n"
        f"**Session** `{s['session']}`"
    )
    return md + (f"\n\n**Last turn** {last}" if last else "")


def _history_choices() -> list[tuple[str, str]]:
    return [(f"{s['title']} · {s['n']} msgs", s["id"]) for s in _store.list_sessions(30)]


def _to_chat(engine: ChatEngine) -> list[dict]:
    return [{"role": m["role"], "content": m["content"]} for m in engine.history()]


def respond(message: str, chat: list[dict], engine: ChatEngine | None):
    engine = engine or _engine()
    chat = list(chat or []) + [{"role": "user", "content": message}]
    answer, shown = {"role": "assistant", "content": ""}, False
    yield chat, "", engine, _stats_md(engine)
    last = ""
    for ev in engine.send(message):
        if ev.kind == "text":
            if not shown:
                chat.append(answer)
                shown = True
            answer["content"] += ev.data
        elif ev.kind == "reset":
            answer["content"] = ""
        elif ev.kind == "tool":
            d = ev.data
            chat.append({
                "role": "assistant",
                "content": f"```json\n{json.dumps(d['arguments'], ensure_ascii=False)}\n```\n→ `{d['result'][:500]}`",
                "metadata": {"title": f"🛠 Used tool: {d['name']}"},
            })
            answer, shown = {"role": "assistant", "content": ""}, False
        elif ev.kind == "notice":
            chat.append({"role": "assistant", "content": ev.data, "metadata": {"title": "ℹ Notice"}})
        elif ev.kind == "error":
            chat.append({"role": "assistant", "content": f"⚠️ {ev.data}"})
        elif ev.kind == "done":
            last = ev.data.line()
        yield chat, "", engine, _stats_md(engine, last)
    yield chat, "", engine, _stats_md(engine, last)


def new_chat(engine: ChatEngine | None):
    engine = engine or _engine()
    engine.new_session()
    return [], engine, _stats_md(engine), gr.update(choices=_history_choices(), value=None)


def load_chat(session_id: str, engine: ChatEngine | None):
    engine = engine or _engine()
    if session_id and engine.load_session(session_id):
        return _to_chat(engine), engine, _stats_md(engine), engine.settings.model, engine.settings.system_prompt
    return gr.update(), engine, _stats_md(engine), gr.update(), gr.update()


def change_model(key: str, engine: ChatEngine | None):
    engine = engine or _engine()
    engine.set_model(key)
    return engine, _stats_md(engine)


def change_system(prompt: str, engine: ChatEngine | None):
    engine = engine or _engine()
    engine.set_system_prompt(prompt)
    return engine, _stats_md(engine)


def _chatbot() -> gr.Chatbot:
    kwargs = dict(label="Nexa", height=560)
    try:  # Gradio 5 needs type="messages"; Gradio 6 removed the argument (messages is the only format)
        return gr.Chatbot(type="messages", **kwargs)
    except TypeError:
        return gr.Chatbot(**kwargs)


def build() -> gr.Blocks:
    settings = Settings()
    with gr.Blocks(title="Nexa by Phanova") as demo:
        engine = gr.State(None)
        gr.Markdown("# Nexa <small>by Phanova</small>\nStreaming chatbot with token-budget memory, tool calling, provider fallback and guardrails.")
        with gr.Row():
            with gr.Column(scale=3):
                chat = _chatbot()
                box = gr.Textbox(
                    placeholder="Ask anything. Try: what is 17.5% of 2,340? or what time is it in Tokyo?", show_label=False, autofocus=True
                )
                with gr.Row():
                    send = gr.Button("Send", variant="primary")
                    new = gr.Button("New chat")
            with gr.Column(scale=1):
                stats = gr.Markdown("Start chatting to see tokens and cost.")
                model = gr.Dropdown(list(MODELS), value=settings.model, label="Model")
                system = gr.Textbox(settings.system_prompt, label="System prompt", lines=5)
                history = gr.Dropdown(_history_choices(), label="Saved chats", value=None)
                refresh = gr.Button("Refresh saved chats", size="sm")

        outputs = [chat, box, engine, stats]
        box.submit(respond, [box, chat, engine], outputs)
        send.click(respond, [box, chat, engine], outputs)
        new.click(new_chat, [engine], [chat, engine, stats, history])
        history.change(load_chat, [history, engine], [chat, engine, stats, model, system])
        refresh.click(lambda: gr.update(choices=_history_choices()), None, history)
        model.change(change_model, [model, engine], [engine, stats])
        system.blur(change_system, [system, engine], [engine, stats])
    return demo


def main() -> None:
    build().queue().launch(server_name=os.getenv("NEXA_HOST", "127.0.0.1"), server_port=int(os.getenv("NEXA_PORT", "7860")))


if __name__ == "__main__":
    main()
