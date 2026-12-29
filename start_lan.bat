@echo off
cd /d "%~dp0"
title Alipay A-Share Fund Quant (LAN Mobile Mode)
echo Starting server in LAN mode (trusted Wi-Fi only) ...
echo.
python app.py 8765 --lan --open
if errorlevel 1 (
  echo.
  echo Fallback: trying C:\Python315\python.exe ...
  "C:\Python315\python.exe" app.py 8765 --lan --open
)
pause
