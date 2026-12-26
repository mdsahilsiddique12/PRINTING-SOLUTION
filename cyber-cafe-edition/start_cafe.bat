@echo off
cd /d "%~dp0"
where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw cafe_desktop_app.py
) else (
    python cafe_desktop_app.py
)
