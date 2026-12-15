@echo off
chcp 949 >nul
title 보수반 작업일지 (블루투스 접속)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [오류] .venv 파이썬을 찾을 수 없습니다.
    pause
    exit /b 1
)

echo ==============================================
echo   보수반 작업일지 - 휴대폰 블루투스 접속 모드
echo   - 블루투스 PAN 주소에만 열립니다 (유선/무선 LAN 불가)
echo   - 휴대폰과 페어링 후 PAN 연결을 먼저 해 주십시오
echo   - 종료: 이 창에서 Ctrl+C
echo ==============================================

".venv\Scripts\python.exe" "app\app.py" --bluetooth

echo.
echo 웹앱이 종료되었습니다. (위에 [중단] 문구가 있으면 블루투스 연결을 확인해 주십시오)
pause
