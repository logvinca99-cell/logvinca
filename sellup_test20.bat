@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -q requests bcrypt openpyxl
python sellup_export.py --limit 20 --out test20.xlsx
pause
