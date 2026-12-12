@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
 echo Python nao encontrado. Instale Python 3.11 ou 3.12.
 pause
 exit /b 1
)
py server.py
pause
