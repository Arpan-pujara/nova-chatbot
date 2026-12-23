"""Input guardrails: mask personal data before it reaches a model, and flag likely prompt injection."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")  # Indian PAN
_AADHAAR = re.compile(r"\b[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}\b")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[ -]?)?(?:\d[ -]?){9,11}\d(?!\w)")

_INJECTION_PATTERNS = [
    r"ignore (all|any|the)? ?(previous|prior|above) (instructions|prompts?)",
    r"disregard (your|the) (system|previous) (prompt|instructions)",
    r"you are now (?!nova)",
    r"reveal (your|the) (system prompt|instructions|hidden)",
    r"print (your|the) system prompt",
    r"developer mode",
    r"jailbreak",
]
_INJECTION = re.compile("|".join(f"(?:{p})" for p in _INJECTION_PATTERNS), re.IGNORECASE)


def _luhn_ok(number: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", number)]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


@dataclass
class GuardResult:
    text: str
    masked: dict[str, int] = field(default_factory=dict)
    injection_flags: list[str] = field(default_factory=list)


def mask_pii(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}

    def sub(pattern: re.Pattern, label: str, check=None):
        nonlocal text

        def repl(m: re.Match) -> str:
            if check and not check(m.group(0)):
                return m.group(0)
            counts[label] = counts.get(label, 0) + 1
            return f"[{label}]"

        text = pattern.sub(repl, text)

    # Order matters: the most specific patterns first.
    sub(_EMAIL, "EMAIL")
    sub(_PAN, "PAN")
    sub(_CARD, "CARD", _luhn_ok)
    sub(_AADHAAR, "AADHAAR")
    sub(_PHONE, "PHONE")
    return text, counts


def check_input(text: str, mask: bool = True) -> GuardResult:
    flags = sorted({m.group(0).lower() for m in _INJECTION.finditer(text)})
    if mask:
        masked_text, counts = mask_pii(text)
        return GuardResult(masked_text, counts, flags)
    return GuardResult(text, {}, flags)
