"""Markdown cleanup shared by every converter."""

from __future__ import annotations

import re


def normalize_markdown(text: str) -> str:
    """Normalize line endings and collapse wasteful blank space.

    Trailing two-space hard breaks are preserved.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n") + "\n" if text.strip() else ""
