@echo off
REM MyBabyPortal 실행 — LAN 전용(127.0.0.1). 외부 노출 없음.
cd /d "%~dp0"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8788
