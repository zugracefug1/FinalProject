@echo off
chcp 949 >nul
title 보수반 작업일지 - 처음 설치
cd /d "%~dp0"

echo ==============================================
echo   전기 보수반 작업일지 - 처음 설치 (한 번만)
echo ==============================================

where python >nul 2>nul
if errorlevel 1 (
    echo [오류] 파이썬을 찾을 수 없습니다.
    echo https://www.python.org 에서 Python 3.11 이상을 설치하고
    echo 설치 화면의 "Add python.exe to PATH" 를 체크한 뒤 다시 실행해 주십시오.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 가상환경을 만듭니다...
    python -m venv .venv
    if errorlevel 1 (
        echo [오류] 가상환경을 만들지 못했습니다.
        pause
        exit /b 1
    )
) else (
    echo [1/3] 가상환경이 이미 있습니다.
)

echo [2/3] 필요한 패키지를 설치합니다 (인터넷 필요)...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo [오류] 패키지 설치에 실패했습니다. 인터넷 연결을 확인해 주십시오.
    pause
    exit /b 1
)

if not exist "data\worklog.db" (
    echo [3/3] 시연용 전기 설비 가상 데이터를 만듭니다...
    ".venv\Scripts\python.exe" "tools\샘플생성.py" --reset-all
) else (
    echo [3/3] 데이터가 이미 있어 그대로 둡니다.
)

echo.
echo ==============================================
echo   설치가 끝났습니다.
echo   - PC 에서 쓰기:   실행.bat
echo   - 휴대폰(블루투스): 실행_블루투스.bat
echo   - AI 정리 기능은 [AI 설정]에 Google API 키를 넣어야 동작합니다.
echo ==============================================
pause
