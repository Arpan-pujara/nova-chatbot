"""Terminal chat with slash commands. Run: uv run nexa"""

from __future__ import annotations

import sys
from datetime import datetime

from .chat import ChatEngine, format_tool
from .config import MODELS

HELP = """Commands:
  /new                 start a new chat
  /history             list saved chats
  /load <id>           resume a saved chat
  /model [name]        show or switch model ({models})
  /system <prompt>     change the system prompt for this chat
  /stats               tokens, context use and cost for this chat
  /summary             show the rolling memory summary
  /help                this help
  /quit                exit"""

DIM, CYAN, YELLOW, RED, RESET = "\033[2m", "\033[36m", "\033[33m", "\033[31m", "\033[0m"


def handle_command(engine: ChatEngine, line: str) -> bool:
    """Returns False when the user wants to quit."""
    cmd, _, arg = line[1:].partition(" ")
    arg = arg.strip()
    if cmd in ("quit", "exit", "q"):
        return False
    if cmd == "new":
        print(f"{DIM}New chat {engine.new_session()}{RESET}")
    elif cmd == "history":
        for s in engine.store.list_sessions():
            when = datetime.fromtimestamp(s["updated_at"]).strftime("%d %b %H:%M")
            print(f"  {s['id']}  {when}  {s['n']:>3} msgs  {s['title']}")
    elif cmd == "load":
        print(f"{DIM}Loaded {arg}{RESET}" if engine.load_session(arg) else f"{RED}No chat with id {arg}{RESET}")
    elif cmd == "model":
        if not arg:
            print(f"Current: {engine.settings.model}. Available: {', '.join(MODELS)}")
        else:
            try:
                engine.set_model(arg)
                print(f"{DIM}Model → {arg}{RESET}")
            except ValueError as e:
                print(f"{RED}{e}{RESET}")
    elif cmd == "system":
        if arg:
            engine.set_system_prompt(arg)
            print(f"{DIM}System prompt updated{RESET}")
        else:
            print(engine.settings.system_prompt)
    elif cmd in ("stats", "cost"):
        for k, v in engine.stats().items():
            print(f"  {k}: {v}")
    elif cmd == "summary":
        print(engine.memory.summary or "(no summary yet)")
    else:
        print(HELP.format(models=", ".join(MODELS)))
    return True


def main() -> None:
    engine = ChatEngine()
    print(f"{CYAN}Nexa{RESET} by Phanova · {engine.settings.model} · type /help for commands, /quit to exit")
    while True:
        try:
            line = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line.startswith("/"):
            if not handle_command(engine, line):
                break
            continue
        print(f"{CYAN}Nexa:{RESET} ", end="", flush=True)
        try:
            for ev in engine.send(line):
                if ev.kind == "text":
                    print(ev.data, end="", flush=True)
                elif ev.kind == "reset":
                    print(f"\n{DIM}  (discarding partial answer){RESET}\n", end="", flush=True)
                elif ev.kind == "tool":
                    print(f"\n{YELLOW}  ⚙ {format_tool(ev.data)}{RESET}\n", end="", flush=True)
                elif ev.kind == "notice":
                    print(f"\n{DIM}  ℹ {ev.data}{RESET}", flush=True)
                elif ev.kind == "error":
                    print(f"\n{RED}  ✖ {ev.data}{RESET}", flush=True)
                elif ev.kind == "done":
                    print(f"\n{DIM}  {ev.data.line()}{RESET}", flush=True)
        except KeyboardInterrupt:
            print(f"\n{DIM}(stopped){RESET}")
    s = engine.stats()
    print(f"{DIM}Session {s['session']}: {s['session_tokens']} tokens, ${s['session_cost_usd']}{RESET}")


if __name__ == "__main__":
    sys.exit(main())
