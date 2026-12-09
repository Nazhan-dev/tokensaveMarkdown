# Changelog

All notable changes to TokenSave Markdown are documented here.
Versions follow semantic versioning, and `1.0.0` marks the complete
M0–M4 roadmap below.

## 1.0.0 — 2026-12-09

M4: packaging, docs, and the final golden corpus.

- Python packaging is now complete: wheel/sdist metadata, MIT license,
  repository URLs, optional-dependency extras, and two console scripts
  (`tsm` and `tokensave-markdown`).
- Frontend assets ship inside the `backend` package as package data, so an
  installed wheel serves the full UI without a source checkout.
- Golden corpus expanded to cover plain text, TSV, JSONL, YAML, TOML, XML,
  Unicode Markdown, multi-page PDF, multi-sheet XLSX, multi-slide PPTX,
  article HTML, and DOCX memos, plus expected-error fixtures for legacy
  Office formats, archives, and scanned PDFs.
- Added a release checklist and packaging metadata tests.

## 0.4.0 — 2026-12-09

M3: BYOK AI providers, capability routing, budgets, and settings.

- Gemini, OpenAI-compatible, and Ollama adapters with keychain-only keys.
- Local-first fallback, AI-first jobs, and hard Keep-local locks.
- Daily/page/size budgets, paid confirmation, free-tier warnings, redaction.
- Route/provider/model-scoped cache and a daily AI-request ledger.

## 0.3.0 — 2026-12-09

M2: LLM and chunked exports, warnings, queue filters, and retry.

- `llm.md` frontmatter profile and token-bounded chunk exports.
- Expandable warnings, queue filters with counts, and job retry.

## 0.2.0 — 2026-12-09

M1: local PDF, Office, HTML, and OCR engines with durable history and cache.

- pdfplumber PDF, Mammoth DOCX, python-pptx, openpyxl, MarkItDown HTML,
  and optional Tesseract OCR.
- SQLite history restored on startup and a SHA-256 content cache.

## 0.1.0 — 2026-12-09

M0: foundation.

- Local web app scaffold, text-to-Markdown slice, preview/export, keychain
  check, converter spike, and the golden-file harness skeleton.
