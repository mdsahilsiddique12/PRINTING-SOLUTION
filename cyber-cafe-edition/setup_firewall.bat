@echo off
title TrayBeam Cyber Cafe - Windows Firewall Setup (Port 8444)
echo Adding Windows Firewall rule for TrayBeam Cyber Cafe (Private Wi-Fi only)...
netsh advfirewall firewall delete rule name="TrayBeam Cyber Cafe (8444)" >nul 2>&1
netsh advfirewall firewall add rule name="TrayBeam Cyber Cafe (8444)" dir=in action=allow protocol=TCP localport=8444 profile=private
if %errorlevel% neq 0 (
    echo [ERROR] Please right-click setup_firewall.bat and choose "Run as administrator".
) else (
    echo [OK] Port 8444 allowed on Private Wi-Fi networks!
)
echo.
pause
