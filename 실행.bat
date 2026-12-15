@echo off
chcp 949 >nul
title 보수반 작업일지
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [오류] .venv 파이썬을 찾을 수 없습니다: %~dp0.venv\Scripts\python.exe
    echo 프로젝트 폴더에서 가상환경을 먼저 준비해 주십시오.
    pause
    exit /b 1
)

echo ==============================================
echo   보수반 작업일지 웹앱을 시작합니다.
echo   주소: http://127.0.0.1:5000
echo   종료하려면 이 창에서 Ctrl+C 를 누르십시오.
echo ==============================================

rem 서버가 뜰 시간을 잠시 준 뒤 브라우저를 엽니다.
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:5000"

".venv\Scripts\python.exe" "app\app.py"

echo.
echo 웹앱이 종료되었습니다.
pause
