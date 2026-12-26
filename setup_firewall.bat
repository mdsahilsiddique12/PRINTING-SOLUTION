@echo off
title LANPulse — Windows Firewall Setup (Private Wi-Fi Only)
echo Adding Windows Firewall rules for LANPulse (Private network profile only)...
echo This allows your phone on the SAME home Wi-Fi to reach your laptop.
echo Public networks remain blocked!
echo.
netsh advfirewall firewall delete rule name="LANPulse HTTP (5050)" >nul 2>&1
netsh advfirewall firewall delete rule name="LANPulse HTTPS (8443)" >nul 2>&1
netsh advfirewall firewall add rule name="LANPulse HTTP (5050)" dir=in action=allow protocol=TCP localport=5050 profile=private
netsh advfirewall firewall add rule name="LANPulse HTTPS (8443)" dir=in action=allow protocol=TCP localport=8443 profile=private
if %errorlevel% neq 0 (
    echo [ERROR] Please right-click setup_firewall.bat and choose "Run as administrator".
) else (
    echo [OK] Firewall rules added for Private Wi-Fi networks!
)
echo.
pause
