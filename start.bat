@echo off
cd /d "%~dp0"
title Alipay A-Share Fund Quant
echo Starting server at http://127.0.0.1:8765 ...
echo.
python app.py 8765 --open
if errorlevel 1 (
  echo.
  echo Fallback: trying C:\Python315\python.exe ...
  "C:\Python315\python.exe" app.py 8765 --open
)
pause
