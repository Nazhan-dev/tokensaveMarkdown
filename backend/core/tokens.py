"""Token estimates and savings math.

These are deliberately tokenizer-free estimates so the app works offline.
A real tokenizer can be plugged in later without changing callers.
"""

from __future__ import annotations

from math import ceil


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    # English prose averages roughly four characters per token. This is an
    # estimate, not a billing number, and is labelled as such in the UI.
    return max(1, ceil(len(text) / 4))


def savings_percent(source_tokens: int | None, markdown_tokens: int | None) -> float | None:
    if not source_tokens or source_tokens <= 0 or markdown_tokens is None:
        return None
    saved = (source_tokens - markdown_tokens) / source_tokens * 100
    return max(0.0, round(saved, 1))
