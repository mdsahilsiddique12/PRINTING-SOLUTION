@echo off
title LANPulse Cyber Cafe Edition - Print Shop Server (HTTPS :8444)
cd /d "%~dp0"
echo Starting LANPulse Cyber Cafe Edition (HTTPS DEFAULT on Port 8444)...
echo First time on phone: tap "Advanced" -^> "Proceed" to trust the shop PC.
echo.
python server.py --port 8444
pause
