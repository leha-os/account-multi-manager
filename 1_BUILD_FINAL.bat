@echo off
title LEHA Multi Manager - One-Step Final Builder
cd /d "%~dp0"

echo.
echo [LEHA] Building LEHA Multi Manager v1.2.0 (.exe + Windows Setup Installer)...
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build.ps1" -OpenFolder -AutoInstallInno %*
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo [ERROR] Build failed with exit code %EXIT_CODE%.
    echo [ERROR] Check the message above or open build_log.txt.
    echo.
    pause
    exit /b %EXIT_CODE%
)

if exist "FINAL\LEHA_Multi_Manager_Setup_1.2.0.exe" (
    set /p "RUN_SETUP=Run Windows Setup Installer now? (Y/N): "
    if /I "%RUN_SETUP%"=="Y" (
        start "" "FINAL\LEHA_Multi_Manager_Setup_1.2.0.exe"
    )
) else if exist "FINAL\LEHA_Multi_Manager_Portable_1.2.0.exe" (
    set /p "RUN_NOW=Launch LEHA Multi Manager now? (Y/N): "
    if /I "%RUN_NOW%"=="Y" (
        start "" "FINAL\LEHA_Multi_Manager_Portable_1.2.0.exe"
    )
)

echo.
echo Done! All final release files are inside the FINAL folder.
pause
exit /b 0
