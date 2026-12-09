# Samples

Small local test files for M0. They are safe to commit.

- `hello.txt` — plain text conversion
- `report.md` — Markdown passthrough and preview rendering
- `table.csv` — GFM table conversion and pipe escaping
- `notes.json` — fenced structured text
- `script.py` — fenced source code
- `page.html` — reserved for the M1 HTML converter

Run `python scripts/make_samples.py` to generate DOCX/PPTX/XLSX samples under
`samples/generated/` when the Office libraries are installed.
