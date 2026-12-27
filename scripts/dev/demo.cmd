@echo off
rem Builds the latest development version and starts its demo. Double-click this file.
cd /d "%~dp0..\.."
backend\.venv\Scripts\python.exe -X utf8 scripts\dev\dev.py --demo %* || pause
