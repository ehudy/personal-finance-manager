@echo off
rem Starts the demo, which has its own invented data. Double-click this file.
if exist "%~dp0scripts\windows\demo.cmd" goto complete
echo Please unpack the whole ZIP file first: right-click it and choose "Extract All".
pause
exit /b 1

:complete
call "%~dp0scripts\windows\demo.cmd"
