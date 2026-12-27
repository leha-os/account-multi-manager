<#
.SYNOPSIS
    One-step production build for LEHA Multi Manager v1.2.0 (Cobalt Blue macOS Edition).
#>
param(
    [switch]$Sign,
    [switch]$SkipTests,
    [switch]$OpenFolder,
    [switch]$AutoInstallInno
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$AppVersion = "1.2.0"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LogPath = Join-Path $ProjectRoot "build_log.txt"
$TranscriptStarted = $false

Push-Location $ProjectRoot

function Resolve-BasePython {
    $candidates = @(
        @{ Exe = "py";      Args = @("-3") },
        @{ Exe = "python";  Args = @() },
        @{ Exe = "python3"; Args = @() }
    )
    foreach ($c in $candidates) {
        $cmd = Get-Command $c.Exe -ErrorAction SilentlyContinue
        if ($cmd) {
            try {
                $ver = & $cmd.Source @($c.Args + @("-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")) 2>$null
                if ($LASTEXITCODE -eq 0 -and $ver -match "^3\.(1[0-9]|[2-9][0-9])") {
                    return @{ Exe = $cmd.Source; Args = $c.Args; Version = $ver.Trim() }
                }
            } catch {}
        }
    }

    $localPythons = @(Get-ChildItem -Path "$env:LocalAppData\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending)
    foreach ($p in $localPythons) {
        return @{ Exe = $p.FullName; Args = @(); Version = "local" }
    }

    throw "Python 3.10+ was not found. Install Python from https://www.python.org/downloads/ (check 'Add python.exe to PATH') and re-run."
}

function Resolve-InnoSetup {
    $cmd = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }

    $paths = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LocalAppData\Programs\Inno Setup 6\ISCC.exe"
    )
    foreach ($p in $paths) {
        if ($p -and (Test-Path -LiteralPath $p)) { return $p }
    }
    return $null
}

function Refresh-WindowsExplorerIcons {
    try {
        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class LehaShellRefresh {
    [DllImport("shell32.dll", CharSet = CharSet.Auto, SetLastError = true)]
    public static extern void SHChangeNotify(int wEventId, int uFlags, IntPtr dwItem1, IntPtr dwItem2);
}
"@ -ErrorAction SilentlyContinue
        [LehaShellRefresh]::SHChangeNotify(0x08000000, 0x0000, [IntPtr]::Zero, [IntPtr]::Zero)
    } catch {}
}

try {
    try {
        Start-Transcript -Path $LogPath -Force | Out-Null
        $TranscriptStarted = $true
    } catch {}

    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host "  LEHA MULTI MANAGER v$AppVersion - COBALT BLUE BUILD" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan

    if (-not (Test-Path "assets\app_icon.ico")) {
        throw "Missing assets\app_icon.ico!"
    }

    # Step 1: Virtual environment
    $venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        $basePy = Resolve-BasePython
        Write-Host "[1/7] Creating virtual environment (.venv) with Python $($basePy.Version)..." -ForegroundColor Cyan
        & $basePy.Exe @($basePy.Args + @("-m", "venv", ".venv"))
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
            throw "Failed to create virtual environment (.venv)."
        }
    } else {
        Write-Host "[1/7] Using existing virtual environment (.venv)..." -ForegroundColor Green
    }

    # Step 2: Dependencies
    Write-Host "[2/7] Installing dependencies..." -ForegroundColor Cyan
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r requirements.txt -r requirements-dev.txt
    if ($LASTEXITCODE -ne 0) {
        throw "pip install failed."
    }

    # Step 3: Unit tests
    if (-not $SkipTests) {
        Write-Host "[3/7] Running unit tests..." -ForegroundColor Cyan
        $env:PYTHONPATH = Join-Path $ProjectRoot "src"
        & $venvPython -m pytest -v
        if ($LASTEXITCODE -ne 0) {
            throw "Unit tests failed."
        }
    } else {
        Write-Host "[3/7] Skipping unit tests (-SkipTests)." -ForegroundColor DarkGray
    }

    # Step 4: PyInstaller standalone executable
    Write-Host "[4/7] Building LEHA_Multi_Manager.exe..." -ForegroundColor Cyan
    if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }
    if (Test-Path "build\LEHA_Multi_Manager") { Remove-Item "build\LEHA_Multi_Manager" -Recurse -Force }

    & $venvPython -m PyInstaller --clean --noconfirm "build\LEHA_Multi_Manager.spec"
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller build failed."
    }

    $distExe = Join-Path $ProjectRoot "dist\LEHA_Multi_Manager.exe"
    if (-not (Test-Path $distExe)) {
        throw "Executable not found at $distExe"
    }

    # Step 5: Verify embedded PE icon resource
    Write-Host "[5/7] Verifying embedded PE icon resource..." -ForegroundColor Cyan
    & $venvPython "scripts\verify_exe_icon.py" $distExe
    if ($LASTEXITCODE -ne 0) {
        throw "PE icon verification failed on $distExe"
    }

    # Optional Authenticode signing of main app .exe BEFORE packaging into Setup Installer
    $hasThumb = (Test-Path Env:CERT_THUMBPRINT) -and (-not [string]::IsNullOrWhiteSpace($env:CERT_THUMBPRINT))
    $hasPfx = (Test-Path Env:CERT_PFX_PATH) -and (Test-Path Env:CERT_PASSWORD) -and (-not [string]::IsNullOrWhiteSpace($env:CERT_PFX_PATH))
    $shouldSign = $Sign -or $hasThumb -or $hasPfx
    if ($shouldSign) {
        Write-Host "[Sign] Signing LEHA_Multi_Manager.exe..." -ForegroundColor Cyan
        & (Join-Path $PSScriptRoot "sign.ps1") -Target $distExe
    }

    $finalDir = Join-Path $ProjectRoot "FINAL"
    if (-not (Test-Path $finalDir)) { New-Item -ItemType Directory -Path $finalDir | Out-Null }
    $portableExe = Join-Path $finalDir "LEHA_Multi_Manager_Portable_$AppVersion.exe"
    Copy-Item -LiteralPath $distExe -Destination $portableExe -Force

    # Step 6: Compile Windows Setup Installer (Inno Setup 6)
    Write-Host "[6/7] Building Windows Setup Installer (with Desktop & Start Menu shortcuts)..." -ForegroundColor Cyan
    $iscc = Resolve-InnoSetup
    if (-not $iscc -and $AutoInstallInno) {
        $winget = Get-Command "winget.exe" -ErrorAction SilentlyContinue
        if ($winget) {
            Write-Host "      Inno Setup not found locally -> installing via winget..." -ForegroundColor Yellow
            & $winget.Source install --id JRSoftware.InnoSetup -e --silent --accept-package-agreements --accept-source-agreements
            $iscc = Resolve-InnoSetup
        }
    }

    $setupExe = $null
    if ($iscc) {
        Write-Host "      Using Inno Setup compiler: $iscc" -ForegroundColor Green
        & $iscc (Join-Path $ProjectRoot "installer\LEHA_Multi_Manager.iss")
        if ($LASTEXITCODE -ne 0) {
            throw "Inno Setup compiler failed."
        }
        $candidateSetup = Join-Path $finalDir "LEHA_Multi_Manager_Setup_$AppVersion.exe"
        if (Test-Path $candidateSetup) {
            $setupExe = $candidateSetup
            & $venvPython "scripts\verify_exe_icon.py" $setupExe
            if ($LASTEXITCODE -ne 0) {
                throw "PE icon verification failed on $setupExe"
            }
            if ($shouldSign) {
                Write-Host "[Sign] Signing Windows Setup Installer..." -ForegroundColor Cyan
                & (Join-Path $PSScriptRoot "sign.ps1") -Target $setupExe
            }
        }
    } else {
        Write-Host "      [INFO] Inno Setup 6 is not installed locally; skipped Setup .exe." -ForegroundColor Yellow
        Write-Host "             Install once via: winget install JRSoftware.InnoSetup" -ForegroundColor Yellow
        Write-Host "             OR push tag v$AppVersion to GitHub to auto-build Setup .exe in GitHub Actions!" -ForegroundColor Yellow
    }

    # Step 7: Checksums & Explorer Icon Cache refresh
    Write-Host "[7/7] Generating SHA256SUMS.txt and refreshing Windows Explorer icon cache..." -ForegroundColor Cyan
    $checksumLines = @()
    if ($setupExe) {
        $hSetup = (Get-FileHash -Path $setupExe -Algorithm SHA256).Hash.ToLower()
        $checksumLines += "$hSetup  $(Split-Path $setupExe -Leaf)"
    }
    $hPort = (Get-FileHash -Path $portableExe -Algorithm SHA256).Hash.ToLower()
    $checksumLines += "$hPort  $(Split-Path $portableExe -Leaf)"
    $checksumLines | Out-File -FilePath (Join-Path $finalDir "SHA256SUMS.txt") -Encoding ascii

    Refresh-WindowsExplorerIcons

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host "  BUILD SUCCESSFUL!" -ForegroundColor Green
    if ($setupExe) {
        $setupMB = [Math]::Round((Get-Item $setupExe).Length / 1MB, 2)
        Write-Host "  Windows Installer : $setupExe ($setupMB MB)" -ForegroundColor Green
    }
    $portMB = [Math]::Round((Get-Item $portableExe).Length / 1MB, 2)
    Write-Host "  Portable App      : $portableExe ($portMB MB)" -ForegroundColor Green
    Write-Host "============================================================" -ForegroundColor Green

    if ($OpenFolder) {
        $selectTarget = if ($setupExe) { $setupExe } else { $portableExe }
        Start-Process "explorer.exe" "/select,`"$selectTarget`""
    }
}
catch {
    Write-Host ""
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[INFO] Full details saved to: $LogPath" -ForegroundColor Yellow
    exit 1
}
finally {
    if ($TranscriptStarted) {
        try { Stop-Transcript | Out-Null } catch {}
    }
    Pop-Location
}
