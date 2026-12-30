@echo off
setlocal
title BolRx
cd /d "%~dp0"
set "ENVDIR=%LOCALAPPDATA%\BolRx\python"
set "PY=%ENVDIR%\Scripts\python.exe"

if not exist .env copy /y .env.example .env >nul

if not exist "%PY%" (
  call :makeenv py -3
  if errorlevel 1 call :makeenv python
  if errorlevel 1 goto nopython
)

fc /b requirements.txt "%ENVDIR%\installed.txt" >nul 2>nul
if errorlevel 1 (
  echo   Getting BolRx ready. This happens once and needs the internet.
  "%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto failed
  copy /y requirements.txt "%ENVDIR%\installed.txt" >nul
)

"%PY%" -m app
if errorlevel 1 goto failed
exit /b 0

:makeenv
%* -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul || exit /b 1
%* -m venv "%ENVDIR%"
exit /b %errorlevel%

:nopython
echo.
echo   BolRx needs Python 3.10 or newer. Get it from https://www.python.org/downloads/
echo   While installing, tick "Add python.exe to PATH". Then open this file again.
goto stop

:failed
echo.
echo   BolRx could not start. The message above says why.
echo   If it was still getting ready, check your internet connection and open this file again.

:stop
echo.
if not defined BOLRX_NO_BROWSER pause
exit /b 1
