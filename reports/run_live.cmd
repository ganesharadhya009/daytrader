@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" -u reports\live_alerts.py >> reports\live.log 2>&1
