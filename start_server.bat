@echo off
setlocal

cd /d "%~dp0"

set "APP_URL=http://127.0.0.1:8501"

echo Starting PW workbench...

powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -Uri '%APP_URL%' -UseBasicParsing -TimeoutSec 2; exit 0 } catch { exit 1 }" >nul 2>nul
if %errorlevel%==0 (
    echo Existing PW workbench detected at %APP_URL%
    start "" "%APP_URL%"
    goto :end
)

where uv >nul 2>nul
if %errorlevel%==0 (
    uv run streamlit run app/main.py --server.address 127.0.0.1 --server.port 8501
    set "RUN_EXIT=%errorlevel%"
    goto :after_run
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m streamlit run app/main.py --server.address 127.0.0.1 --server.port 8501
    set "RUN_EXIT=%errorlevel%"
    goto :after_run
)

echo.
echo Could not find uv or .venv\Scripts\python.exe
echo Please run "uv sync" first, then try again.
pause
goto :end

:after_run
if not "%RUN_EXIT%"=="0" (
    echo.
    echo PW workbench exited with error code %RUN_EXIT%.
    echo If port 8501 is already in use, close the existing Streamlit window first.
    pause
)

:end
endlocal
