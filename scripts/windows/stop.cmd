@echo off
rem Stops the application. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd stop %* & pause & exit /b
