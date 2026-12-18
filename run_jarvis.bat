@echo off
rem Starts Jarvis and restarts it automatically if it ever stops or crashes.
cd /d "%~dp0"
:loop
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
) else (
    python main.py
)
if errorlevel 3 if not errorlevel 4 goto stop
timeout /t 5 /nobreak >nul
goto loop
:stop
echo Jarvis stopped: add your API key to .env first.
pause
