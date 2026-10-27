@echo off
rem Restart ChallengeX Analytics: stop the background server (if running), then start it again.
rem   restart.bat          live data (data\analytics.duckdb)
rem   restart.bat mock     synthetic in-memory data (start.bat options pass through, e.g. nollm)
call "%~dp0stop.bat"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~dp0start.bat" %*
exit /b %ERRORLEVEL%
