@echo off
title LANPulse — Local Wi-Fi Print & Remote PC Hub
cd /d "%~dp0"
echo Starting LANPulse (100%% Local HTTP Mode on Port 5050)...
echo Press Ctrl+C to stop the server.
echo.
python server.py --port 5050
pause
