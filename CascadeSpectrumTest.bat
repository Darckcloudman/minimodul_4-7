@echo off
chcp 65001 >nul
echo ============================================
echo   KUBATRON v1.6.1 - Cascade Spectrum
echo ============================================
echo.
cd /d "%~dp0"
start "KUBATRON" python main.py
exit
