@echo off
rem Finds Python and calls scripts\launcher.py, which does the work. For Windows.
rem Usage: scripts\run.cmd setup    (or start, stop, status, update, backup, restore)
setlocal EnableExtensions DisableDelayedExpansion
set "ROOT=%~dp0.."
set "PYTHON=%ROOT%\backend\.venv\Scripts\python.exe"

rem A standalone package brings its own Python, for everything.
if not exist "%ROOT%\python\python.exe" goto installed
"%ROOT%\python\python.exe" -I -X utf8 "%ROOT%\scripts\launcher.py" %* & call exit /b %%ERRORLEVEL%%

:installed
rem Setup and update replace the application's packages, so they run with a Python outside of them.
if /i "%~1"=="setup" goto with_uv
if /i "%~1"=="update" goto with_uv
if not exist "%PYTHON%" goto with_uv
"%PYTHON%" -I -X utf8 "%ROOT%\scripts\launcher.py" %* & call exit /b %%ERRORLEVEL%%

:with_uv
set "PATH=%PATH%;%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Microsoft\WinGet\Links"
where /q uv
if errorlevel 1 goto no_uv
cd /d "%ROOT%"
rem Windows reads this file line by line while it runs, and an update may replace it. So the last step is one line.
rem Its second half passes on the result. Without the number, the program that called this file would always get 0.
uv run --no-project --managed-python --python 3.14 -- python -I -X utf8 scripts\launcher.py %* & call exit /b %%ERRORLEVEL%%

:no_uv
echo The setup needs uv. The file docs\INSTALLATION.md, section 1, explains how to install it.
exit /b 1
