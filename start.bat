@echo off
title LANPulse - Local Wi-Fi Hub (HTTPS Default)
cd /d "%~dp0"
echo Starting LANPulse (Encrypted HTTPS DEFAULT on Port 8443)...
echo First time on phone: tap "Advanced" -^> "Proceed" to trust your laptop.
echo (Tip: run "python server.py --http" only if you need plain HTTP :5050)
echo Press Ctrl+C to stop the server.
echo.
python server.py --https --port 8443
pause
