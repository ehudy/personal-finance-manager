@echo off
rem Starts a demo with an invented household. It has its own data and never touches yours. Double-click this file.
cd /d "%~dp0..\.."
call scripts\run.cmd demo %* || pause
