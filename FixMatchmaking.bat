@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0dist\Dota 2 Matchmaking Fixer\Dota 2 Matchmaking Fixer.exe" (
    start "" "%~dp0dist\Dota 2 Matchmaking Fixer\Dota 2 Matchmaking Fixer.exe" %*
    exit /b 0
)

if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" "%~dp0run_fix_matchmaking.py" %*
    exit /b %ERRORLEVEL%
)

where py >nul 2>nul
if %ERRORLEVEL% equ 0 (
    py -3 "%~dp0run_fix_matchmaking.py" %*
    exit /b %ERRORLEVEL%
)

python "%~dp0run_fix_matchmaking.py" %*
exit /b %ERRORLEVEL%
