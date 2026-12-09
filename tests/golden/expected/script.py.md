```python
from pathlib import Path

def count_markdown_files(folder: Path) -> int:
    return sum(1 for _ in folder.rglob("*.md"))

if __name__ == "__main__":
    print(count_markdown_files(Path(".")))
```
