@echo off
rem Builds and starts the latest development version, with its own data. Double-click this file.
cd /d "%~dp0..\.."
backend\.venv\Scripts\python.exe -X utf8 scripts\dev\dev.py --finished %* || pause
