# TokenSave Markdown

A local-first converter that turns documents into clean, LLM-ready Markdown.

## Why it exists

- Feeding page images to a model on every prompt is expensive.
- A Markdown file is smaller, reusable, and easier to read.
- Local conversion should handle the easy 90 percent.

## Two modes

| Mode | Network | Key | AI use |
| --- | --- | --- | --- |
| Local | Never | No | None |
| AI-Assisted | Only when needed | Yes | Fallback |

> The app should always prefer the cheapest reliable route.

## Example

```python
from backend.converters.registry import convert_file
from backend.converters.base import ConversionOptions

result = convert_file("report.pdf", ConversionOptions())
print(result.markdown_tokens)
```

## Links

- [Project plan](https://example.com/plan)
- [Markdown spec](https://commonmark.org/)

## Next

1. PDF and Office converters
2. OCR for scans
3. BYOK provider layer
