@echo off
rem Makes bolrx-server.tar.gz, the file to copy to the server. Your .env with the keys is never put in it.
cd /d "%~dp0"
"%SystemRoot%\System32\tar.exe" -czf bolrx-server.tar.gz --exclude=__pycache__ app web Caddyfile Dockerfile docker-compose.yml requirements.txt .dockerignore setup.sh
if errorlevel 1 (echo It did not work.) else (echo Ready: bolrx-server.tar.gz)
pause
