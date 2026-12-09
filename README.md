# TokenSave Markdown

A local-first converter that turns documents into clean, LLM-ready Markdown — and keeps AI token spend under control.

Two modes:

- **Local** — deterministic conversion on your machine. No key, no network, zero tokens.
- **AI-Assisted** — bring your own provider key (Gemini, any OpenAI-compatible endpoint, or Ollama). Local conversion still runs first; AI is used only where local tools are not confident.

## Status

**M0 — foundation.** The app runs, converts text/Markdown/CSV/JSON files, previews rendered Markdown, and downloads the result. Format engines and the AI provider layer arrive in later milestones.

## Why

Feeding a PDF or a pile of page images to an LLM on every prompt is expensive. A clean Markdown file is smaller, reusable, and easier for a model to read. TokenSave Markdown exists to produce that file cheaply:

1. Convert locally whenever possible.
2. Use free or user-supplied AI only for hard pages.
3. Cache results so the same file never costs twice.
4. Report the estimated token difference.

## Run

Requirements: Windows 10/11, Python 3.11+.

```bat
run.bat
```

Or manually:

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m backend.app
```

The app opens at <http://127.0.0.1:8765>.

## CLI

```bat
tsm --version
tsm doctor
tsm doctor --keychain-test
tsm convert samples\hello.txt -o out\hello.md
tsm serve
```

`tsm.bat` works without activating the virtual environment. After
`pip install -e .`, the `tsm` console script is also available inside the venv.

## Tests

```bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

Converter output is pinned by golden files in `tests/golden`. After an
intentional format change, regenerate and review the diff:

```bat
set UPDATE_GOLDEN=1
.venv\Scripts\python -m pytest tests\test_golden.py
set UPDATE_GOLDEN=
```

## What works in M0

- Drag-and-drop upload, queue, live status, and per-job errors.
- Text-family conversion: Markdown, plain text, CSV/TSV, JSON/JSONL, XML,
  YAML, TOML, INI, and source code.
- GFM table output for delimited files, with pipe escaping and row/column caps.
- Rendered and raw Markdown preview, copy, and `.md` download.
- Token estimate per job (`~source -> ~markdown`) and a savings percentage.
- OS keychain round-trip check from Settings.
- Local environment doctor and converter spike report.
- Offline-friendly UI: `marked` and DOMPurify are vendored, not loaded from a CDN.
- No telemetry and no outbound requests in Local mode.

## Not in M0

- PDF, Office, HTML, and OCR conversion (M1).
- Durable history and the content-addressed cache (M1).
- AI provider setup and the two-mode router (M3). The UI shows the mode switch
  and provider slots now, disabled, so the shape is visible.
- Audio/video transcription and the export profiles (`llm.md`, chunks).

## Project layout

```text
backend/                 FastAPI app, conversion core, provider adapters
  api/routes.py          uploads, jobs, SSE progress, preview, download
  core/                  config, keychain, probe, jobs, tokens, validation
  core/providers/        provider contracts (adapters arrive in M3)
  converters/            local converters; text-family in M0
frontend/                vanilla JS UI
  vendor/                pinned marked + DOMPurify (offline)
cli.py                   tsm command line
scripts/                 doctor, converter spike, sample generator
tests/                   pytest suite
samples/                 small local test files
requirements.txt         runtime dependencies
requirements-optional.txt  Docling, OCR, HTML, ebook engines
```

## Converter spike

MarkItDown is installed with PDF/DOCX/PPTX/XLSX support so we can compare
engines before writing M1 converters:

```bat
.venv\Scripts\python scripts\spike.py
.venv\Scripts\python scripts\spike.py samples "..\tryOn\samples"
```

The report is written to the app data folder under `output/spike-report.md`
(gitignored). It is a local diagnostic, not a committed artifact.

## Security model

- The server binds to `127.0.0.1` only.
- The browser talks to the local backend; API keys never enter the frontend.
- CSP, `X-Content-Type-Options`, `Referrer-Policy`, and frame denial are set.
- Uploads are size-capped, saved under generated job IDs, and checked by
  extension and content probing before conversion.
- Deleting a job removes its source and result files.

## Privacy

- Local mode makes no outbound network calls.
- API keys are stored only in the OS keychain (Windows Credential Manager),
  never in config files, logs, or the browser.
- No telemetry.

## Roadmap

- **M0** — scaffold, local text slice, preview/export, keychain check, converter spike.
- **M1** — PDF/Office/HTML/OCR conversion, normalization, validation, cache, CLI parity.
- **M2** — queue polish, history, exports (`llm.md`, chunks), warnings UI.
- **M3** — BYOK provider layer, two modes, capability routing, budgets.
- **M4** — packaging, docs, golden test corpus.

## License

TBD.
