@echo off
rem Shows whether the application is running and healthy. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd status %* & pause & exit /b
