"""Golden-file harness for converter output.

Each fixture under ``tests/golden/inputs`` has a matching Markdown snapshot
under ``tests/golden/expected``. Converters are expected to reproduce the
snapshot byte for byte once normalization runs.

Regenerate snapshots after an intentional format change:

    set UPDATE_GOLDEN=1
    .venv\\Scripts\\python -m pytest tests/test_golden.py

Review the diff before committing regenerated files.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from backend.converters.base import ConversionOptions
from backend.converters.registry import convert_file

GOLDEN_DIR = Path(__file__).parent / "golden"
INPUT_DIR = GOLDEN_DIR / "inputs"
EXPECTED_DIR = GOLDEN_DIR / "expected"

CASES = (
    sorted(path for path in INPUT_DIR.glob("*") if path.is_file()) if INPUT_DIR.exists() else []
)


@pytest.mark.parametrize("source", CASES, ids=lambda path: path.name)
def test_golden_conversion(source: Path) -> None:
    expected_path = EXPECTED_DIR / f"{source.name}.md"

    result = convert_file(source, ConversionOptions())

    if os.environ.get("UPDATE_GOLDEN") == "1":
        expected_path.parent.mkdir(parents=True, exist_ok=True)
        expected_path.write_text(result.markdown, encoding="utf-8", newline="\n")

    assert expected_path.exists(), f"missing golden snapshot: {expected_path}"
    expected = expected_path.read_text(encoding="utf-8")
    assert result.markdown == expected.replace("\r\n", "\n")
