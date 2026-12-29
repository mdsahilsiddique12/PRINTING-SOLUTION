@echo off
title TrayBeam Cyber Cafe Edition - Terminal Mode (HTTPS :8444)
cd /d "%~dp0"
echo Starting TrayBeam Cyber Cafe Edition in terminal mode (HTTPS :8444)...
python server.py --port 8444
pause
