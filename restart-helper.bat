@echo off
REM internal one-shot helper (ASCII only): restart server on an elevated console
net session >nul 2>&1 || exit /b 2
for /f "tokens=5" %%P in ('netstat -ano ^| findstr :8757 ^| findstr LISTENING') do (
  taskkill /F /PID %%P >nul 2>&1
)
set "PYCMD="
where py >nul 2>&1 && set "PYCMD=py -3"
if not defined PYCMD (
  for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%D\python.exe" set "PYCMD=%%D\python.exe"
  )
)
if not defined PYCMD set "PYCMD=python"
ping -n 2 127.0.0.1 >nul
start "SlotLock" %PYCMD% "%~dp0server.py"
