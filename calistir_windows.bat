@echo off
setlocal
cd /d "%~dp0"
title ARCA Document Studio - Baslatici

echo ==================================================
echo        ARCA DOCUMENT STUDIO - KURULUM

echo ==================================================
echo.
where py >nul 2>&1
if errorlevel 1 (
  echo [HATA] Python 3 yuklu olmali. Python 3.11, 3.12 veya 3.13 kullanin.
  pause
  exit /b 1
)
where npm >nul 2>&1
if errorlevel 1 (
  echo [HATA] Node.js ve npm bulunamadi. Node.js 22 LTS yukleyin.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Python sanal ortami olusturuluyor...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
)
echo [2/3] Backend kutuphaneleri denetleniyor...
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 goto :error

echo [3/3] Angular ve PrimeNG kutuphaneleri denetleniyor...
pushd frontend
if not exist "node_modules\@angular\cli" (
  call npm install
  if errorlevel 1 (
    popd
    goto :error
  )
)
popd

echo.
echo API ve Angular baslatiliyor...
start "ARCA Python API" cmd /k call "%~dp0baslat_api_windows.bat"
start "" cmd /c "timeout /t 9 /nobreak >nul & start http://127.0.0.1:4200"
pushd frontend
call npm start
popd
exit /b 0

:error
echo.
echo [HATA] Kurulum tamamlanamadi. Yukaridaki hatayi kontrol edin.
pause
exit /b 1
