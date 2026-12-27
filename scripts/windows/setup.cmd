@echo off
rem Installs or repairs the application, then starts it. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd setup %* & pause & exit /b
