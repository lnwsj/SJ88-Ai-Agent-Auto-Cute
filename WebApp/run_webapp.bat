@echo off
chcp 65001 >nul
cd /d "%~dp0.."
echo ============================================================
echo   SJ88 AutoCute Studio WebApp (TTS-Only + Kinetic Motion)
echo   URL: http://127.0.0.1:8888
echo ============================================================
py -3.11 WebApp\app.py --host 127.0.0.1 --port 8888
pause
