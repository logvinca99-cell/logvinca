@echo off
chcp 65001 >nul
cd /d "%~dp0"
python sellup_export.py %*
pause
