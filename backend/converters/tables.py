"""Shared GFM table rendering for delimited text, PDFs, and spreadsheets."""

from __future__ import annotations

MAX_TABLE_ROWS = 200
MAX_TABLE_COLS = 30


def md_cell(value: object) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r", "").replace("\n", "<br>").strip()


def rows_to_markdown(
    rows: list[list[object]],
    *,
    max_rows: int = MAX_TABLE_ROWS,
    max_cols: int = MAX_TABLE_COLS,
    row_warning: str | None = None,
    col_warning: str | None = None,
) -> tuple[str, list[str]]:
    """Render rows as a GFM table, capping rows and columns.

    The first row is the header. Empty input yields an empty string.
    """
    warnings: list[str] = []
    rows = [list(row) for row in rows if row is not None]
    if not rows:
        return "", warnings

    if len(rows) > max_rows + 1:
        rows = rows[: max_rows + 1]
        warnings.append(row_warning or f"Table truncated to the first {max_rows} data rows.")

    if any(len(row) > max_cols for row in rows):
        warnings.append(col_warning or f"Table truncated to the first {max_cols} columns.")

    width = min(max(len(row) for row in rows), max_cols)
    if width == 0:
        return "", warnings

    header = rows[0][:width] + [""] * max(0, width - len(rows[0]))
    lines = [
        "| " + " | ".join(md_cell(cell) or " " for cell in header) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]

    for row in rows[1:]:
        padded = row[:width] + [""] * max(0, width - len(row))
        lines.append("| " + " | ".join(md_cell(cell) for cell in padded) + " |")

    return "\n".join(lines) + "\n", warnings
