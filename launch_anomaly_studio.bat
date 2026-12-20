@echo off
set ANOMALY_STUDIO_ROOT=%~dp0
if not exist "%~dp0AnomalyStudio.exe" (
  echo [Anomaly Studio] ERROR: AnomalyStudio.exe not found next to this script.
  echo Please extract the complete Windows archive and try again.
  pause
  exit /b 1
)
start "" "%~dp0AnomalyStudio.exe"
