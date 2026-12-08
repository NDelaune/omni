@echo off
setlocal
cd /d "%~dp0"
set "OMNI_ENV=%LOCALAPPDATA%\Omni\runtime"
if not exist "%OMNI_ENV%\Scripts\python.exe" (
  python -m venv "%OMNI_ENV%"
  if errorlevel 1 goto failed
)
"%OMNI_ENV%\Scripts\python.exe" -c "import sys; from importlib.metadata import version; from pathlib import Path; sys.exit(any(version(n)!=v for n,v in (line.split('==') for line in Path('requirements.txt').read_text().splitlines() if line)))" 2>nul
if errorlevel 1 (
  "%OMNI_ENV%\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)
"%OMNI_ENV%\Scripts\python.exe" app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Omni could not start. Review the error above.
pause
exit /b 1

