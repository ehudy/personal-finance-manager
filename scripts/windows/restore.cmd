@echo off
rem Replaces your data by a backup, after a preview and a question. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd restore %* & pause & exit /b
