@echo off
cd /d "%~dp0"
start "" powershell -NoProfile -Command "Start-Sleep -Milliseconds 1200; Start-Process 'http://127.0.0.1:8123/weread_easy_report.html'"
python easy_report_server.py
