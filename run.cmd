@echo off
rem Project launcher. Picks a Python that has the dependencies.
rem   run.cmd                 - interactive menu, keeps the window open
rem   run.cmd --list          - stages and status
rem   run.cmd --region ulyanovskaya --to card --force
setlocal
cd /d "%~dp0"

set "CHECK=import docx, lxml, numpy, openpyxl, osmium"
set "PYEXE=py -3.12"
%PYEXE% -c "%CHECK%" >nul 2>&1
if not errorlevel 1 goto :run
set "PYEXE=py -3.11"
%PYEXE% -c "%CHECK%" >nul 2>&1
if not errorlevel 1 goto :run
set "PYEXE=python"
%PYEXE% -c "%CHECK%" >nul 2>&1
if errorlevel 1 goto :no_python

:run
%PYEXE% scripts\run.py %*
set "EXIT_CODE=%ERRORLEVEL%"
goto :finish

:no_python
echo Python with dependencies not found. Run: powershell -ExecutionPolicy Bypass -File setup.ps1
set "EXIT_CODE=1"

:finish
rem Если запустили двойным щелчком, окно не должно закрываться сразу.
if "%~1"=="" (
  echo.
  echo Готово. Нажмите любую клавишу, чтобы закрыть окно.
  pause >nul
)
exit /b %EXIT_CODE%
