@echo off
setlocal
title MAP - Bench Vision Agent (Alibaba Cloud)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo ERROR: MAP's Python environment is missing.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -u "scripts\local_vision_agent.py" %*
if not "%ERRORLEVEL%"=="0" (
  echo.
  pause
)
