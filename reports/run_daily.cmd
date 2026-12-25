@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" -u reports\daily_telegram.py >> reports\daily.log 2>&1
