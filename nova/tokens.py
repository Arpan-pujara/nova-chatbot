"""Token counting with tiktoken (local, no network after the first download of an encoding)."""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache

import tiktoken

# Rough per-message overhead of chat formatting (role markers etc.), as in OpenAI's cookbook.
MESSAGE_OVERHEAD = 4
REPLY_PRIMER = 3


log = logging.getLogger(__name__)
_WORDS = re.compile(r"\w+|[^\w\s]")


class _ApproxEncoding:
    """Used only if tiktoken can't load its vocabulary (first run with no internet). Roughly 1.3 tokens per word."""

    name = "approx"

    def encode(self, text: str, **_kwargs) -> list[int]:
        return [0] * round(len(_WORDS.findall(text)) * 1.3)


@lru_cache(maxsize=8)
def get_encoding(name: str):
    for candidate in (name, "o200k_base"):  # older tiktoken lacks o200k_harmony (gpt-oss); o200k_base is its base
        try:
            return tiktoken.get_encoding(candidate)
        except (KeyError, ValueError):
            continue
        except Exception as e:  # tiktoken downloads the vocabulary once and caches it; offline that fails
            log.warning("tiktoken could not load %s (%s); using an approximate token count", candidate, e)
            break
    return _ApproxEncoding()


def count_text(text: str, encoding: str = "o200k_base") -> int:
    # disallowed_special=() so user text containing "<|endoftext|>" is counted instead of raising
    return len(get_encoding(encoding).encode(text or "", disallowed_special=()))


def count_message(message: dict, encoding: str = "o200k_base") -> int:
    n = MESSAGE_OVERHEAD + count_text(str(message.get("content") or ""), encoding)
    if message.get("tool_calls"):
        n += count_text(json.dumps(message["tool_calls"]), encoding)
    return n


def count_messages(messages: list[dict], encoding: str = "o200k_base") -> int:
    return sum(count_message(m, encoding) for m in messages) + REPLY_PRIMER
