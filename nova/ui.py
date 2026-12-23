"""Gradio web UI. Run: uv run nova-ui  (then open http://localhost:7860)

Private by design: each browser tab gets its own in-memory chat. Nothing is written to a database or to disk,
and the chat is erased when the page is closed or refreshed. (The terminal app keeps its own local history.)
"""

from __future__ import annotations

import html
import json
import os
import threading
import time
from dataclasses import dataclass, field

import gradio as gr

from .chat import ChatEngine
from .config import MODELS, Settings
from .limits import Limits, VisitorQuota
from .store import Store
from .theme import CSS, EMPTY_STATE, FOOTER, HEAD, JS, PRIVACY_NOTE, header, theme

LIMITS = Limits()
IDLE_TTL_SECONDS = int(os.getenv("NOVA_IDLE_TTL_SECONDS", "1800"))  # a forgotten open tab is wiped after this


@dataclass
class Visitor:
    """Everything one browser tab owns. Held only in that tab's Gradio session state."""

    engine: ChatEngine = field(default_factory=lambda: new_engine())
    quota: VisitorQuota = field(default_factory=VisitorQuota)
    last_seen: float = field(default_factory=time.time)


def new_engine() -> ChatEngine:
    settings = Settings(db_path=":memory:", metrics_path=None)  # in memory only; no metrics file either
    return ChatEngine(settings, Store(":memory:"))


# Chats are held here, in server memory only, keyed by the browser tab's session id.
# Gradio's own session state would keep a closed tab's data for an hour so it can reconnect;
# this registry lets us erase it the moment the tab is closed.
_VISITORS: dict[str, Visitor] = {}
_LOCK = threading.Lock()


def visitor_for(request: gr.Request) -> Visitor:
    key = request.session_hash or "local"
    with _LOCK:
        _sweep_idle()
        v = _VISITORS.get(key)
        if v is None:
            v = _VISITORS[key] = Visitor()
        v.last_seen = time.time()
        return v


def forget(request: gr.Request) -> None:
    """Runs when the visitor closes or refreshes the page: their chat is erased immediately."""
    with _LOCK:
        v = _VISITORS.pop(request.session_hash or "local", None)
    if v is not None:
        v.engine.close()


def _sweep_idle() -> None:
    now = time.time()
    for key in [k for k, v in _VISITORS.items() if now - v.last_seen > IDLE_TTL_SECONDS]:
        _VISITORS.pop(key).engine.close()


def active_visitors() -> int:
    return len(_VISITORS)


def _stats_md(engine: ChatEngine, last: str = "") -> str:
    s = engine.stats()
    used = min(1.0, s["context_tokens"] / max(1, s["context_budget"]))
    summary = ' <span class="px-chip">summary active</span>' if s["has_summary"] else ""
    last_html = f"<br><strong>Last turn</strong><br>{html.escape(last)}" if last else ""
    return f"""<div class="px-stats">
<strong>Model</strong> <span class="px-chip">{html.escape(s["model"])}</span><br>
<strong>Context</strong> {s["context_tokens"]:,} / {s["context_budget"]:,} tokens{summary}
<div class="px-meter"><span style="width:{used:.0%}"></span></div>
<strong>This chat</strong> {s["session_tokens"]:,} tokens · ${s["session_cost_usd"]:.6f}{last_html}
</div>"""


def _placeholder_stats() -> str:
    return '<div class="px-stats">Start chatting to see tokens, context use and cost.</div>'


def respond(message: str, chat: list[dict], request: gr.Request):
    visitor = visitor_for(request)
    engine = visitor.engine
    message = (message or "").strip()
    if not message:
        yield chat, "", _stats_md(engine)
        return
    chat = list(chat or []) + [{"role": "user", "content": message}]
    refusal = LIMITS.check(visitor.quota)
    if refusal:
        chat.append({"role": "assistant", "content": refusal, "metadata": {"title": "ℹ Limit reached"}})
        yield chat, "", _stats_md(engine)
        return

    answer, shown, last = {"role": "assistant", "content": ""}, False, ""
    yield chat, "", _stats_md(engine)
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
            chat.append(
                {
                    "role": "assistant",
                    "content": f"```json\n{json.dumps(d['arguments'], ensure_ascii=False)}\n```\n→ `{d['result'][:500]}`",
                    "metadata": {"title": f"🛠 Used tool: {d['name']}"},
                }
            )
            answer, shown = {"role": "assistant", "content": ""}, False
        elif ev.kind == "notice":
            chat.append({"role": "assistant", "content": ev.data, "metadata": {"title": "ℹ Notice"}})
        elif ev.kind == "error":
            chat.append({"role": "assistant", "content": f"⚠️ {ev.data}"})
        elif ev.kind == "done":
            last = ev.data.line()
            LIMITS.record_cost(ev.data.cost_usd)
        yield chat, "", _stats_md(engine, last)


def pick_example(evt: gr.SelectData) -> str:
    """Puts a clicked example prompt in the message box. Gradio passes the event only to a parameter typed gr.SelectData."""
    value = evt.value
    return value.get("text", "") if isinstance(value, dict) else str(value or "")


def new_chat(request: gr.Request):
    visitor = visitor_for(request)
    visitor.engine.new_session()  # the old conversation is dropped from memory
    return [], _stats_md(visitor.engine)


def change_model(key: str, request: gr.Request):
    visitor = visitor_for(request)
    visitor.engine.set_model(key)
    return _stats_md(visitor.engine)


def change_system(prompt: str, request: gr.Request):
    visitor = visitor_for(request)
    visitor.engine.set_system_prompt(prompt)
    return _stats_md(visitor.engine)


def build() -> gr.Blocks:
    settings = Settings()
    with gr.Blocks(title="Nova · Phanova", fill_width=True) as demo:
        gr.HTML(header(os.getenv("NOVA_REPO_URL")))
        with gr.Row(equal_height=False, elem_classes="px-row"):
            with gr.Column(scale=1, min_width=290, elem_classes=["px-card", "px-side"]):
                gr.HTML("<h4>Session</h4>")
                stats = gr.HTML(_placeholder_stats())
                new = gr.Button("New chat", variant="secondary")
                gr.HTML("<h4>Settings</h4>")
                model = gr.Dropdown(list(MODELS), value=settings.model, label="Model")
                system = gr.Textbox(settings.system_prompt, label="System prompt", lines=3, max_lines=30, elem_classes="px-sys")
            with gr.Column(scale=3, elem_classes=["px-card", "px-main"]):
                chat = gr.Chatbot(
                    show_label=False,
                    height=640,
                    autoscroll=True,
                    elem_classes="px-chat",
                    placeholder=EMPTY_STATE,
                    buttons=["copy", "copy_all"],  # no "share": chats never leave this tab
                    examples=[{"text": t} for t in ("What is 17.5% of 2,340?", "What time is it in Tokyo?", "Explain RAG in 3 lines")],
                )
                with gr.Row(elem_classes="px-composer"):
                    box = gr.Textbox(placeholder="Message Nova…", show_label=False, autofocus=True, container=False, scale=8)
                    send = gr.Button("Send", variant="primary", scale=1, min_width=96)
        gr.HTML(PRIVACY_NOTE)
        gr.HTML(FOOTER)

        outputs = [chat, box, stats]
        # One loading indicator, on the chat only: the stats panel and input box update silently.
        busy = dict(show_progress="minimal", show_progress_on=[chat])
        quiet = dict(show_progress="hidden")
        box.submit(respond, [box, chat], outputs, **busy)
        send.click(respond, [box, chat], outputs, **busy)
        chat.example_select(pick_example, None, box, **quiet).then(respond, [box, chat], outputs, **busy)
        new.click(new_chat, None, [chat, stats], **quiet)
        model.change(change_model, [model], [stats], **quiet)
        system.blur(change_system, [system], [stats], **quiet)
        demo.unload(forget)  # tab closed or refreshed → chat erased
    return demo


LAUNCH_STYLE = dict(theme=theme(), css=CSS, head=HEAD, js=JS)


def main() -> None:
    build().queue(default_concurrency_limit=int(os.getenv("NOVA_CONCURRENCY", "8"))).launch(
        server_name=os.getenv("NOVA_HOST", "127.0.0.1"),
        server_port=int(os.getenv("NOVA_PORT") or os.getenv("PORT") or "7860"),
        **LAUNCH_STYLE,
    )


if __name__ == "__main__":
    main()
