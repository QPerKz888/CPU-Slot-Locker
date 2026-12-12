@echo off
setlocal EnableExtensions
cd /d "%~dp0"

REM ============================================
REM  Slot Lock launcher  (self-elevating)
REM  Chinese UI served at http://127.0.0.1:8757
REM  Requires any Python 3.8+ (stdlib only, no pip)
REM ============================================

REM ---- 1. self-elevate to Administrator ----
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

REM ---- 2. locate a Python 3 ----
set "PYCMD="
where py >nul 2>&1 && set "PYCMD=py -3"
if not defined PYCMD python -c "import sys" >nul 2>&1 && set "PYCMD=python"
if not defined PYCMD (
  for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%D\python.exe" set "PYCMD=%%D\python.exe"
  )
)
if not defined PYCMD (
  for /d %%D in ("C:\Python3*") do (
    if exist "%%D\python.exe" set "PYCMD=%%D\python.exe"
  )
)
if not defined PYCMD (
  echo [ERROR] Python 3.8+ not found. Install it and re-run this bat.
  pause
  exit /b 1
)

title SlotLock ^| close this window to stop the monitor
echo Using interpreter: %PYCMD%
echo.
%PYCMD% "%~dp0server.py"
pause
