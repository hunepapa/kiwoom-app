@echo off
chcp 65001 > nul
echo ========================================================
echo   키움증권 REST API 스마트폰 앱(PWA) 자동 설치
echo ========================================================
echo.

python --version > nul 2>&1
if %errorlevel% neq 0 (
    echo [오류] Python이 설치되어 있지 않습니다.
    echo https://www.python.org/downloads/ 에서 Python 3.10 이상을 먼저 설치해주세요.
    echo (설치 시 반드시 'Add Python to PATH' 체크박스를 선택하세요!)
    pause
    exit /b
)

echo [1/3] 가상환경(venv) 생성 중...
python -m venv venv

echo [2/3] 필수 라이브러리 설치 중...
call venv\Scripts\activate.bat
pip install --upgrade pip
pip install -r requirements.txt

echo [3/3] 환경설정 파일(.env) 준비 중...
if not exist .env (
    copy .env.example .env > nul
)

echo.
echo ========================================================
echo   설치가 완료되었습니다!
echo   이제 '2_앱서버실행.bat' 파일을 더블클릭하세요.
echo   (API 키는 메모장이나 스마트폰 앱 우측 상단 ⚙️에서 입력 가능)
echo ========================================================
pause
