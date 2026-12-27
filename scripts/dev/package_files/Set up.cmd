@echo off
rem Prepares the application, creates its shortcut on the desktop, and starts it. Double-click this file.
if exist "%~dp0scripts\windows\setup.cmd" goto complete
echo Please unpack the whole ZIP file first: right-click it and choose "Extract All".
pause
exit /b 1

:complete
call "%~dp0scripts\windows\setup.cmd"
