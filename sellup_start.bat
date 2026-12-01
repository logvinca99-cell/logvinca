@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -q requests bcrypt openpyxl
python sellup_export.py %*
pause
