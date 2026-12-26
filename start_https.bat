@echo off
title LANPulse - Local Wi-Fi Hub (Encrypted HTTPS)
cd /d "%~dp0"
echo Starting LANPulse (Encrypted Self-Signed HTTPS Mode on Port 8443)...
echo Note: Your phone browser will show a warning the FIRST time for the local cert.
echo Tap "Advanced" -^> "Proceed" to trust your laptop.
echo.
python server.py --https --port 8443
pause
