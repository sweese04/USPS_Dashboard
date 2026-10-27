@echo off
rem Stop the background ChallengeX Analytics server started by start.bat.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\app-control.ps1" stop
exit /b %ERRORLEVEL%
