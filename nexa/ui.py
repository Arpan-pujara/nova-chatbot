"""Gradio web UI. Run: uv run nexa-ui  (then open http://localhost:7860)"""

from __future__ import annotations

import html
import json
import os

import gradio as gr

from .chat import ChatEngine
from .config import MODELS, Settings
from .store import Store
from .theme import CSS, EMPTY_STATE, FOOTER, HEAD, JS, header, theme

_store = Store(Settings().db_path)  # one shared DB; each browser tab gets its own engine/session


def _engine() -> ChatEngine:
    return ChatEngine(store=_store)


def _stats_md(engine: ChatEngine, last: str = "") -> str:
    s = engine.stats()
    used = min(1.0, s["context_tokens"] / max(1, s["context_budget"]))
    summary = ' <span class="px-chip">summary active</span>' if s["has_summary"] else ""
    last_html = f"<br><strong>Last turn</strong><br>{html.escape(last)}" if last else ""
    return f"""<div class="px-stats">
<strong>Model</strong> <span class="px-chip">{html.escape(s['model'])}</span><br>
<strong>Context</strong> {s['context_tokens']:,} / {s['context_budget']:,} tokens{summary}
<div class="px-meter"><span style="width:{used:.0%}"></span></div>
<strong>This chat</strong> {s['session_tokens']:,} tokens · ${s['session_cost_usd']:.6f}{last_html}
</div>"""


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


def build() -> gr.Blocks:
    settings = Settings()
    with gr.Blocks(title="Nexa by Phanova", fill_width=True) as demo:
        engine = gr.State(None)
        gr.HTML(header(os.getenv("NEXA_REPO_URL")))
        with gr.Row(equal_height=True, elem_classes="px-row"):
            with gr.Column(scale=3, elem_classes="px-card"):
                chat = gr.Chatbot(
                    show_label=False, height=560, elem_classes="px-chat", placeholder=EMPTY_STATE,
                    examples=[{"text": t} for t in ("What is 17.5% of 2,340?", "What time is it in Tokyo?", "Explain RAG in 3 lines")],
                )
                with gr.Row(elem_classes="px-composer"):
                    box = gr.Textbox(placeholder="Message Nexa…", show_label=False, autofocus=True, container=False, scale=8)
                    send = gr.Button("Send", variant="primary", scale=1, min_width=96)
            with gr.Column(scale=1, min_width=290, elem_classes=["px-card", "px-side"]):
                gr.HTML("<h4>Session</h4>")
                stats = gr.HTML(_stats_md_placeholder())
                new = gr.Button("New chat", variant="secondary")
                gr.HTML("<h4>Settings</h4>")
                model = gr.Dropdown(list(MODELS), value=settings.model, label="Model")
                system = gr.Textbox(settings.system_prompt, label="System prompt", lines=4, max_lines=8)
                history = gr.Dropdown(_history_choices(), label="Saved chats", value=None)
                refresh = gr.Button("Refresh saved chats", size="sm", variant="secondary")
        gr.HTML(FOOTER)

        outputs = [chat, box, engine, stats]
        box.submit(respond, [box, chat, engine], outputs)
        send.click(respond, [box, chat, engine], outputs)
        chat.example_select(lambda e: e.value["text"], None, box).then(respond, [box, chat, engine], outputs)
        new.click(new_chat, [engine], [chat, engine, stats, history])
        history.change(load_chat, [history, engine], [chat, engine, stats, model, system])
        refresh.click(lambda: gr.update(choices=_history_choices()), None, history)
        model.change(change_model, [model, engine], [engine, stats])
        system.blur(change_system, [system, engine], [engine, stats])
    return demo


def _stats_md_placeholder() -> str:
    return '<div class="px-stats">Start chatting to see tokens, context use and cost.</div>'


LAUNCH_STYLE = dict(theme=theme(), css=CSS, head=HEAD, js=JS)


def main() -> None:
    build().queue().launch(
        server_name=os.getenv("NEXA_HOST", "127.0.0.1"),
        server_port=int(os.getenv("NEXA_PORT", "7860")),
        favicon_path=None,
        **LAUNCH_STYLE,
    )


if __name__ == "__main__":
    main()
