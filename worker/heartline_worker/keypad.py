"""Keypad (DTMF) answer parsing. Mirrors web/lib/keypad.ts."""

from __future__ import annotations

from typing import Literal

Parsed = Literal["yes", "no", "unsure"]

DIGIT_MAP: dict[str, Parsed] = {"1": "yes", "2": "no", "3": "unsure"}


def parse_digit(digit: str | None) -> Parsed | None:
    """Map a pressed key to yes/no/unsure. Anything else (incl. no input) -> None."""
    if digit is None:
        return None
    return DIGIT_MAP.get(digit.strip()[:1]) if digit.strip() else None
