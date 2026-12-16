@echo off
chcp 65001 > nul
if not exist venv (
    echo [안내] 먼저 '1_설치하기.bat' 파일을 실행해 주세요.
    pause
    exit /b
)

call venv\Scripts\activate.bat
start "" http://localhost:8000
python server.py
pause
