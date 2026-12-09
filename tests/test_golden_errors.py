"""Golden error corpus: inputs that must fail with actionable messages.

Success snapshots live in ``tests/golden/expected``; this module pins the
failure side of the corpus so unsupported or unreadable files never degrade
into silent empty Markdown.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.converters.base import ConversionError, ConversionOptions, UnsupportedFormat
from backend.converters.registry import convert_file

ERROR_DIR = Path(__file__).parent / "golden" / "errors"

CASES = [
    pytest.param("legacy.doc", UnsupportedFormat, "Save it as .docx", id="legacy-doc"),
    pytest.param("legacy.xls", UnsupportedFormat, "Save it as .xlsx", id="legacy-xls"),
    pytest.param("archive.zip", UnsupportedFormat, "Unsupported file type", id="archive"),
    pytest.param("scanned.pdf", ConversionError, "no text layer", id="scanned-pdf"),
]


@pytest.mark.parametrize("name,error_type,message_part", CASES)
def test_golden_error(name: str, error_type: type[Exception], message_part: str) -> None:
    source = ERROR_DIR / name
    assert source.exists(), f"missing golden error fixture: {source}"
    with pytest.raises(error_type) as caught:
        convert_file(source, ConversionOptions())
    assert message_part.lower() in str(caught.value).lower()
