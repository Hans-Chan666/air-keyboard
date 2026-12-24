@echo off
rem air-keyboard server launcher (console mode, normal privileges).
rem For elevated games, use launcher.py -> "Start service" (admin / UAC).
setlocal
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -m server
pause