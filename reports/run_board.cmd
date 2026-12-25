@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" -u reports\live_board.py >> reports\board.log 2>&1
