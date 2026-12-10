# TokenSave Markdown

A local-first converter that turns documents into clean, LLM-ready Markdown — and keeps AI token spend under control.

Two modes:

- **Local** — deterministic conversion on your machine. No key, no network, zero tokens.
- **AI-Assisted** — bring your own provider key (Gemini, any OpenAI-compatible endpoint, or Ollama). Local conversion still runs first; AI is used only where local tools are not confident.

## Status

**1.0.0 — M4 complete: packaging, docs, and the final golden corpus.** PDF,
Word, PowerPoint, Excel, HTML, and image OCR convert locally, jobs persist in
SQLite, and identical files come from a content cache. AI-Assisted mode adds
Gemini, OpenAI-compatible, and Ollama providers with local-first fallback,
per-file locks, budgets, and keychain-only keys. The wheel is self-contained:
frontend assets ship inside the package, so `pip install` works from a built
distribution without a source checkout.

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

Or install a built wheel (the UI assets are bundled in the package):

```bat
python -m pip install build
python -m build
python -m pip install dist\tokensave_markdown-1.0.0-py3-none-any.whl
tokensave-markdown
```

Both `tsm` and `tokensave-markdown` console scripts are installed. Release
steps live in [docs/RELEASE.md](docs/RELEASE.md).

The app opens at <http://127.0.0.1:8765>.

## Code to use to run the web paste at : PS C:\Users\nazha\Documents\Default Project\tokensaveMarkdown>
```bat
cd "C:\Users\nazha\Documents\Default Project\tokensaveMarkdown"
.\run.bat
```

## CLI

```bat
tsm --version
tsm doctor
tsm doctor --keychain-test
tsm convert samples\hello.txt -o out\hello.md
tsm convert report.pdf --max-pages 40 --ocr-language eng
tsm convert report.pdf --profile llm
tsm convert report.pdf --chunks --chunk-tokens 1500
tsm convert scan.pdf --mode assisted
tsm convert scan.pdf --ai-first --provider google --model gemini-2.5-flash
tsm convert sensitive.pdf --keep-local
tsm providers
tsm providers google --test
tsm providers ollama --models
tsm cache
tsm cache --clear
tsm serve
```

`tsm.bat` works without activating the virtual environment. After
`pip install -e .`, the `tsm` console script is also available inside the venv.

## Tests

```bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

Converter output is pinned by the golden corpus in `tests/golden`: committed
inputs with byte-exact expected Markdown for text, TSV, JSONL, YAML, TOML,
XML, Unicode Markdown, PDF, DOCX, PPTX, XLSX, and HTML, plus expected-error
fixtures for legacy Office files, archives, and scanned PDFs. Binary fixtures
are generated with `tools/fixtures.py` (no writer libraries needed for DOCX or
PDF). After an intentional format change, regenerate and review the diff:

```bat
set UPDATE_GOLDEN=1
.venv\Scripts\python -m pytest tests\test_golden.py
set UPDATE_GOLDEN=
```

## What works in 1.0 (M4)

- Drag-and-drop upload, queue, live status, and per-job errors.
- Text-family conversion: Markdown, plain text, CSV/TSV, JSON/JSONL, XML,
  YAML, TOML, INI, and source code.
- **PDF** — page text, GFM tables, page markers, page limits, metadata titles.
  Scanned pages are transcribed with OCR when Tesseract is installed and are
  reported clearly when it is not.
- **Word (.docx)** — headings, paragraphs, lists, and tables through Mammoth.
- **PowerPoint (.pptx)** — one section per slide, speaker text, and tables.
- **Excel (.xlsx)** — one GFM table per sheet, with row/column caps.
- **HTML** — readable article text through MarkItDown, with title detection.
- **Images** — PNG/JPEG/WebP/BMP/TIFF text through local Tesseract OCR.
- **LLM-ready export** — `LLM .md` adds small YAML frontmatter (title, source,
  format, engine, token estimate, warnings) and leaves the converted body intact.
- **Chunked export** — `Chunks .zip` splits the result on headings, paragraphs,
  and code blocks into token-bounded parts, with an `index.md` table of contents.
  The budget defaults to ~2000 tokens and is configurable
  (`conversion.chunk_tokens`) or per request (`?max_tokens=`).
- **Warnings UI** — queue cards expand to show every warning; the preview lists
  them above the content.
- **Queue filters** — All / Working / Ready / Failed, with live counts.
- **Retry** — failed jobs can be re-run while their source file is still present.
- **AI-Assisted BYOK mode** — Gemini, any OpenAI-compatible chat-completions
  endpoint, or local Ollama. Keys live only in the OS keychain; Settings can
  save/remove/test keys, load live models, and edit base URL/model without ever
  displaying a saved key.
- **Capability-aware routing** — local-first by default, AI-first per upload,
  or a hard Keep-local lock. Provider choice respects file type (PDF, image,
  audio, video, text), the configured default/fallback chain, and an explicit
  per-job provider.
- **Budgets and privacy gates** — daily AI request cap, PDF pages-per-AI-job
  cap, file-size gate, paid-model confirmation, free-tier warnings, and regex
  redaction for text sent to a provider. AI usage is recorded locally.
- **Faithful AI transcription prompt** — providers are instructed to reproduce
  content in Markdown without summarizing or adding commentary.
- **Route-aware cache** — local and AI results are cached separately; AI entries
  are scoped by provider and model so changing models cannot reuse the wrong
  transcription.
- **Packaging** — complete wheel/sdist metadata, MIT license, repository URLs,
  optional-dependency extras (`dev`, `ocr`, `html`, `pdf-layout`, `ebook`),
  self-contained frontend assets inside the `backend` package, and the
  `tokensave-markdown` console script alongside `tsm`. See
  [docs/RELEASE.md](docs/RELEASE.md).
- **Final golden corpus** — 22 success snapshots plus 4 expected-error cases
  pinning converter output and actionable failures, with packaging metadata
  tests that keep the release lean and reproducible.
- GFM table output with pipe escaping and row/column caps.
- Rendered and raw Markdown preview, copy, and `.md` download.
- Token estimate per job (`~source -> ~markdown`) and a savings percentage.
- Durable history in `tokensave.db` and a content-addressed cache. Cache hits
  and size are visible in Settings and can be cleared there.
- OS keychain round-trip check from Settings.
- Local environment doctor and converter spike report.
- Offline-friendly UI: `marked` and DOMPurify are vendored, not loaded from a CDN.
- No telemetry and no outbound requests in Local mode.

## Not in 1.0

- A native desktop installer/wrapper; packaging ships the Python wheel/sdist
  and the `run.bat` source launcher.
- Legacy binary Office formats (`.doc`, `.ppt`, `.xls`); the app suggests
  saving as the modern extension instead.
- PDF layout reconstruction and multi-column ordering beyond pdfplumber's
  text and table extraction.
- OCR for PDFs is capped per job to keep conversion predictable.

## Conversion engines

| Input | Primary engine | Notes |
| --- | --- | --- |
| PDF | `pdfplumber` | Text, tables, page markers; OCR fallback per page |
| DOCX | `mammoth` + `markdownify` | Falls back to MarkItDown |
| PPTX | `python-pptx` | Text and tables; images/charts skipped |
| XLSX | `openpyxl` | Values only; formulas use cached results |
| HTML | MarkItDown | Optional Trafilatura boost if installed |
| Images | `pytesseract` + Tesseract | Optional; errors are actionable |
| Text family | built-in | No third-party engine |

All engines run on the local machine. MarkItDown remains installed as a
fallback and comparison engine.

## Project layout

```text
backend/                 FastAPI app, conversion core, provider adapters
  api/routes.py          uploads, jobs, SSE progress, exports, retry, providers, settings
  core/                  config, keychain, probe, history, cache, exports, tokens, ai routing
  core/providers/        Gemini, OpenAI-compatible, and Ollama BYOK adapters
  converters/            text, PDF, Office, HTML, image OCR, registry
  frontend/              vanilla JS UI, shipped as package data in the wheel
    vendor/              pinned marked + DOMPurify (offline)
cli.py                   tsm command line
scripts/                 doctor, converter spike, sample generator
tests/                   pytest suite and golden snapshots
tools/fixtures.py        generates test documents without writer libraries
samples/                 small local test files
requirements.txt         runtime dependencies
requirements-optional.txt  Docling, OCR, HTML, ebook engines
```

## Converter spike

MarkItDown is installed with PDF/DOCX/PPTX/XLSX support so engines can be
compared against the native converters:

```bat
.venv\Scripts\python scripts\spike.py
.venv\Scripts\python scripts\spike.py samples "..\tryOn\samples"
```

The report is written to the app data folder under `output/spike-report.md`
(gitignored). It is a local diagnostic, not a committed artifact.

## Security model

- The server binds to `127.0.0.1` only.
- The browser talks to the local backend; API keys never enter the frontend
  except as a one-way password field submitted to the local backend, which
  writes them directly to the OS keychain. Saved keys are never returned.
- Settings writes go through an allow-listed patcher that rejects secret-shaped
  fields, so `config.json` stays key-free.
- CSP, `X-Content-Type-Options`, `Referrer-Policy`, and frame denial are set.
- Uploads are size-capped, saved under generated job IDs, and checked by
  extension and content probing before conversion.
- Deleting a job removes its source and result files. The cache entry is kept
  until cleared from Settings or `tsm cache --clear`.
- The history database stores metadata only: filenames, hashes, status, engine,
  provider/model, routing locks, usage counts, and token estimates. Converted
  text and source files stay in job folders.

## Privacy

- Local mode makes no outbound network calls. AI calls happen only in
  AI-Assisted mode, only for jobs that are not locked with Keep local, and only
  to the provider/base URL the user configured.
- Free-tier providers may log sent content; jobs using them carry a warning.
- API keys are stored only in the OS keychain (Windows Credential Manager),
  never in config files, logs, or the browser.
- No telemetry.

## Roadmap

- **M0** — scaffold, local text slice, preview/export, keychain check, converter spike.
- **M1** — PDF/Office/HTML/OCR conversion, durable history, content cache, CLI parity.
- **M2** — LLM-ready export, chunked export, warnings UI, queue filters, retry.
- **M3** — BYOK provider layer, two modes, capability routing, budgets.
- **M4** — packaging, docs, golden test corpus. *(complete in 1.0.0)*

## License

MIT. See [LICENSE](LICENSE).
