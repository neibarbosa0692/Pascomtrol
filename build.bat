@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale Python 3.11 ou 3.12 e marque Add Python to PATH.
  pause
  exit /b 1
)
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
py -m PyInstaller --noconfirm --clean --onefile --console --name PascomServer --add-data "web;web" --add-data "config;config" --collect-all zeroconf server.py
if errorlevel 1 (
  echo Falha ao compilar. Veja as mensagens acima.
  pause
  exit /b 1
)
if not exist release mkdir release
copy /Y dist\PascomServer.exe release\PascomServer.exe
xcopy /E /I /Y web release\web >nul
xcopy /E /I /Y config release\config >nul
echo.
echo Executavel criado em release\PascomServer.exe
echo Mantenha as pastas web e config ao lado do executavel.
pause
