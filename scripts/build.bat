@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" -OpenFolder -AutoInstallInno %*
set "EC=%ERRORLEVEL%"
if not "%EC%"=="0" pause
exit /b %EC%
