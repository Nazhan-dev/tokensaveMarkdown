# Release checklist

TokenSave Markdown ships as a Python wheel/sdist plus the `run.bat` source
launcher for Windows. There is no app-owned service and no bundled API key.

## Before tagging

1. Bump the version in both places, keeping them identical:
   - `backend/__init__.py` (`__version__`)
   - `pyproject.toml` (`project.version`)
2. Add a dated entry at the top of `CHANGELOG.md`.
3. Run the full verification set:

   ```bat
   .venv\Scripts\python -m compileall -q backend cli.py tools scripts tests
   .venv\Scripts\python -m pytest
   .venv\Scripts\python scripts\check_env.py
   .venv\Scripts\python cli.py doctor
   ```

4. If converter output changed intentionally, regenerate and review goldens:

   ```bat
   set UPDATE_GOLDEN=1
   .venv\Scripts\python -m pytest tests\test_golden.py
   set UPDATE_GOLDEN=
   git diff tests\golden
   ```

## Build and inspect

```bat
.venv\Scripts\python -m pip install build
.venv\Scripts\python -m build
```

Confirm the wheel is self-contained — it must include the frontend assets
under `backend/frontend/` (index, CSS, JS, favicon, and vendored libraries),
the `cli` module, and both console scripts (`tsm`, `tokensave-markdown`).

Smoke-test an installed copy in a clean environment:

```bat
python -m venv %TEMP%\tsm-smoke
%TEMP%\tsm-smoke\Scripts\python -m pip install dist\tokensave_markdown-*.whl
%TEMP%\tsm-smoke\Scripts\tsm.exe doctor
%TEMP%\tsm-smoke\Scripts\tsm.exe serve --no-browser
```

Then open the printed local URL, convert one text file and one PDF, and check
Settings shows an empty keychain for every provider (no keys ship with the app).

## Publish

```bat
git add -A
git commit -m "release: X.Y.Z"
git push origin main
```

Artifacts in `dist/` are gitignored; attach the wheel (and sdist if desired)
to a GitHub release manually when publishing.
