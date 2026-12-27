@echo off
rem Starts the application, or opens it if it is already running. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd start %* || pause
