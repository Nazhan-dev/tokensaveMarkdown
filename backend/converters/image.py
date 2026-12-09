"""Image to Markdown via local OCR (Tesseract).

OCR is optional. Without it, images fail with an actionable error instead of
being sent anywhere.
"""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

from ..core.probe import ProbeResult
from ..core.tokens import estimate_tokens
from .base import ConversionError, ConversionOptions, ConversionResult

OCR_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class ImageConverter:
    name = "ocr"
    extensions = OCR_EXTENSIONS

    def can_handle(self, probe: ProbeResult) -> bool:
        return probe.kind == "image" and probe.extension in OCR_EXTENSIONS

    def available(self) -> bool:
        return (
            _module("pytesseract")
            and _module("PIL")
            and shutil.which("tesseract") is not None
        )

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult:
        if not self.available():
            raise ConversionError(
                "OCR is not available. Install Tesseract OCR "
                "(https://github.com/UB-Mannheim/tesseract/wiki), then run: "
                ".venv\\Scripts\\python -m pip install pytesseract Pillow"
            )

        try:
            import pytesseract
            from PIL import Image
        except ImportError as exc:  # pragma: no cover - covered by available()
            raise ConversionError(f"OCR dependencies are missing: {exc}") from exc

        try:
            with Image.open(path) as image:
                text = pytesseract.image_to_string(image, lang=options.ocr_language or "eng")
        except Exception as exc:  # noqa: BLE001 - report engine failures
            raise ConversionError(f"OCR failed: {exc}") from exc

        text = text.strip()
        if not text:
            raise ConversionError("OCR found no readable text in the image.")

        return ConversionResult(
            markdown=text + "\n",
            engine=self.name,
            method="local",
            title=path.stem,
            warnings=["OCR output can contain mistakes; review it before use."],
            source_tokens=estimate_tokens(text),
        )


def _module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False
