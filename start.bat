@echo off
rem Start ChallengeX Analytics in the background.
rem   start.bat          live data (data\analytics.duckdb), and the local AI model if set up
rem   start.bat mock     synthetic data (a throwaway temp folder, fresh on every start)
rem   start.bat nollm    don't start the local AI model (Ollama)
rem Options combine: start.bat mock nollm
set "ARGS="
:args
if "%~1"=="" goto run
if /i "%~1"=="mock" set "ARGS=%ARGS% -Mock"
if /i "%~1"=="nollm" set "ARGS=%ARGS% -NoLlm"
shift
goto args
:run
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\app-control.ps1" start %ARGS%
exit /b %ERRORLEVEL%
