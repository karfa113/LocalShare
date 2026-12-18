@echo off
REM Run LocalShare from source on Windows:  run.bat [--share C:\Media] [--start-sharing] [--port 8000]
cd /d "%~dp0"
if not exist .venv ( py -3 -m venv .venv )
call .venv\Scripts\activate.bat
pip install -q -r backend\requirements.txt
if not exist frontend\dist\index.html ( pushd frontend & call npm install --no-audit --no-fund & call npm run build & popd )
cd backend
python -m app %*
