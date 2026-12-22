@echo off
rem Starts the panel bridge in the background. First run creates a private Python environment.
setlocal
cd /d "%~dp0"
if exist .venv\ready goto run
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
echo Setting up the panel bridge, this happens once...
%PY% -m venv .venv || goto fail
.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto fail
echo ok> .venv\ready
:run
start "" .venv\Scripts\pythonw.exe -m micropanel %*
exit /b 0
:fail
echo.
echo Setup failed. Python 3.9 or newer from python.org is needed, plus internet access for the first run.
pause
exit /b 1
