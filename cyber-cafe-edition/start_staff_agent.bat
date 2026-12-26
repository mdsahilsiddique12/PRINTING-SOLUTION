@echo off
title LANPulse Cyber Cafe - Staff PC Agent
cd /d "%~dp0"
set /p SRV=Enter Owner Server URL (e.g. https://192.168.1.4:8444): 
set /p SID=Enter Your Staff ID (e.g. S101): 
set /p SPIN=Enter Your Staff PIN: 
python staff_agent.py --server "%SRV%" --id "%SID%" --pin "%SPIN%"
pause
