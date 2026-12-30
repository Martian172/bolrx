@echo off
rem For whoever runs BolRx. Shows if the AI is connected. Never shows a key.
cd /d "%~dp0"
echo.
"%LOCALAPPDATA%\BolRx\python\Scripts\python.exe" -m app.check
echo.
pause
