@echo off
rem Makes a backup in the backup folder and checks it. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd backup %* & pause & exit /b
