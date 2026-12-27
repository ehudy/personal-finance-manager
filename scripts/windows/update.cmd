@echo off
rem Updates an installation made with Git. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd update %* & pause & exit /b
