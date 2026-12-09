"""Output checks that catch common conversion and AI failures."""

from __future__ import annotations

import re

preamble_markers = (
    "here is the markdown",
    "here's the markdown",
    "sure, here",
    "certainly, here",
    "below is the markdown",
)


def validate_markdown(markdown: str) -> list[str]:
    warnings: list[str] = []
    if not markdown.strip():
        warnings.append("Output is empty.")
        return warnings

    fences = re.findall(r"^\s*```", markdown, flags=re.MULTILINE)
    if len(fences) % 2 != 0:
        warnings.append("Unbalanced code fences: an opening ``` has no closing fence.")

    head = markdown.lstrip()[:240].lower()
    for marker in preamble_markers:
        if head.startswith(marker):
            warnings.append("Output starts with a chat preamble instead of clean Markdown.")
            break

    if len(markdown) > 0 and "\ufffd" in markdown:
        warnings.append("Output contains replacement characters; source encoding may be wrong.")

    return warnings
