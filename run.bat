@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is required. Install it from https://www.python.org/downloads/
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 exit /b 1
  echo Installing dependencies...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  if errorlevel 1 exit /b 1
  ".venv\Scripts\python.exe" -m pip install -e .
  if errorlevel 1 exit /b 1
) else (
  ".venv\Scripts\python.exe" -c "import fastapi, httpx, keyring, pdfplumber, mammoth, markdownify, pptx, openpyxl" >nul 2>nul
  if errorlevel 1 (
    echo Installing updated dependencies...
    ".venv\Scripts\python.exe" -m pip install -e .
    if errorlevel 1 exit /b 1
  )
)

".venv\Scripts\python.exe" -m backend.app
