@echo off
cd /d %~dp0
if not exist venv python -m venv venv
call venv\Scripts\activate
pip install -q -r requirements.txt
echo Servidor em http://localhost:5000
set API_KEY=panela1
python app.py
