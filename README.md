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
tsm convert samples\hello.txt -o out\hello.md
tsm serve
```

## Project layout

```text
backend/        FastAPI app, conversion core, provider adapters
frontend/       vanilla JS UI, vendored marked + DOMPurify
cli.py          tsm command line
scripts/        environment doctor, converter spike, sample generator
tests/          pytest suite
samples/        small local test files
```

## Current limits

- M0 ships the text-family converter only. PDF, Office, HTML, and OCR are M1.
- AI providers are not wired yet (M3). The AI switch is present but disabled.
- Jobs live in memory for the current session; results are written to the app data folder.

## Privacy

- Local mode makes no outbound network calls.
- API keys are stored only in the OS keychain (Windows Credential Manager), never in config files, logs, or the browser.
- No telemetry.

## Roadmap

- **M0** — scaffold, local text slice, preview/export, keychain check, converter spike.
- **M1** — PDF/Office/HTML/OCR conversion, normalization, validation, cache, CLI parity.
- **M2** — queue polish, history, exports (`llm.md`, chunks), warnings UI.
- **M3** — BYOK provider layer, two modes, capability routing, budgets.
- **M4** — packaging, docs, golden test corpus.

## License

TBD.
