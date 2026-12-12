@echo off
setlocal
chcp 65001 >nul
set "NoDefaultCurrentDirectoryInExePath=1"
set "launcher=%~dp0launch.py"
cd /d "%SystemRoot%\System32" || exit /b 1
where.exe py.exe >nul 2>nul
if errorlevel 1 goto python
py.exe -3 -I -X utf8 "%launcher%"
goto done
:python
python.exe -I -X utf8 "%launcher%"
:done
if not errorlevel 1 exit /b 0
echo Check Python 3.11+ and README.md.
pause
exit /b 1
