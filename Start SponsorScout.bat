@echo off
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if exist "%PY%" goto packages

echo Setting up SponsorScout. This happens once and takes a few minutes.
where py >nul 2>nul && py -3 -m venv .venv
if not exist "%PY%" python -m venv .venv
if not exist "%PY%" (
  echo.
  echo Python is missing. Install it from https://www.python.org/downloads/ and open this file again.
  pause
  exit /b 1
)

:packages
fc /b requirements.txt .venv\installed.txt >nul 2>nul && goto start
echo Installing what SponsorScout needs...
"%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo.
  echo The install didn't finish. Check your internet connection and open this file again.
  pause
  exit /b 1
)
copy /y requirements.txt .venv\installed.txt >nul

:start
"%PY%" -m sponsorscout %*
if errorlevel 1 pause
