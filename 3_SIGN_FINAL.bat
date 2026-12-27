@echo off
title LEHA Multi Manager - Authenticode Code Signing
cd /d "%~dp0"

if not exist "FINAL\LEHA_Multi_Manager_Portable_1.2.0.exe" (
    echo [ERROR] Build files not found in FINAL\!
    echo [INFO] Please run 1_BUILD_FINAL.bat first.
    echo.
    pause
    exit /b 1
)

echo ============================================================
echo   LEHA Multi Manager - Authenticode Code Signing Wizard
echo ============================================================
echo   1. Sign with PFX certificate file (.pfx)
echo   2. Sign with Hardware Token / Windows Cert Store (Thumbprint)
echo.
set /p "MODE=Choose signing method (1 or 2): "

if "%MODE%"=="1" (
    set /p "CERT_PFX_PATH=Drag & drop or enter full path to .pfx file: "
    set "CERT_PFX_PATH=%CERT_PFX_PATH:"=%"
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$sec = Read-Host 'Enter PFX password' -AsSecureString; $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec); $env:CERT_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr); & '.\scripts\build.ps1' -Sign -SkipTests -OpenFolder"
) else if "%MODE%"=="2" (
    set /p "CERT_THUMBPRINT=Enter certificate SHA1 thumbprint: "
    set "CERT_THUMBPRINT=%CERT_THUMBPRINT: =%"
    powershell -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\build.ps1' -Sign -SkipTests -OpenFolder"
) else (
    echo Cancelled.
    pause
    exit /b 0
)

if errorlevel 1 (
    echo.
    echo [ERROR] Signing failed. See details above.
    pause
    exit /b 1
)

echo.
echo [OK] Signed app + installer and updated FINAL\SHA256SUMS.txt!
pause
exit /b 0
