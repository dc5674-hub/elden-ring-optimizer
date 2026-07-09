@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   B Wiki 防具爬虫（独立数据，不覆盖 armor_db.csv）
echo ========================================
echo.

where conda >nul 2>&1
if %errorlevel%==0 call conda activate er_env 2>nul

REM 全量约 558 条，预计 15-30 分钟
python scrape_armor.py --workers 1 --delay 1.0

pause
