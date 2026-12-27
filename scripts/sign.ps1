<#
.SYNOPSIS
    Sign and verify LEHA Multi Manager executables and installers using Windows Authenticode.
#>
param(
    [Parameter(Mandatory = $false)]
    [string]$Target = "FINAL\LEHA_Multi_Manager_Setup_1.2.0.exe",

    [Parameter(Mandatory = $false)]
    [string]$TimestampUrl = "http://timestamp.digicert.com"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $Target)) {
    throw "Target executable not found: $Target"
}

function Resolve-SignTool {
    $cmd = Get-Command "signtool.exe" -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }

    $kitRoot = "${env:ProgramFiles(x86)}\Windows Kits\10\bin"
    if (Test-Path $kitRoot) {
        $found = Get-ChildItem -Path $kitRoot -Filter "signtool.exe" -Recurse -ErrorAction SilentlyContinue |
                 Where-Object { $_.FullName -match "\\x64\\signtool\.exe$" } |
                 Sort-Object FullName -Descending |
                 Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    throw "signtool.exe was not found. Install Windows 10/11 SDK (Signing Tools for Desktop Apps)."
}

$signTool = Resolve-SignTool
Write-Host "[LEHA Sign] Using signtool: $signTool" -ForegroundColor Cyan

$signArgs = @(
    "sign",
    "/fd", "SHA256",
    "/tr", $TimestampUrl,
    "/td", "SHA256",
    "/d", "LEHA Multi Manager"
)

if ((Test-Path Env:CERT_THUMBPRINT) -and (-not [string]::IsNullOrWhiteSpace($env:CERT_THUMBPRINT))) {
    Write-Host "[LEHA Sign] Signing with Certificate Store / Hardware Token thumbprint..." -ForegroundColor Cyan
    $signArgs += @("/sha1", $env:CERT_THUMBPRINT)
}
elseif ((Test-Path Env:CERT_PFX_PATH) -and (-not [string]::IsNullOrWhiteSpace($env:CERT_PFX_PATH))) {
    if (-not (Test-Path -LiteralPath $env:CERT_PFX_PATH)) {
        throw "CERT_PFX_PATH does not exist: $($env:CERT_PFX_PATH)"
    }
    if (-not (Test-Path Env:CERT_PASSWORD) -or [string]::IsNullOrWhiteSpace($env:CERT_PASSWORD)) {
        throw "CERT_PASSWORD environment variable is required when using CERT_PFX_PATH."
    }
    Write-Host "[LEHA Sign] Signing with PFX certificate..." -ForegroundColor Cyan
    $signArgs += @("/f", $env:CERT_PFX_PATH, "/p", $env:CERT_PASSWORD)
}
else {
    throw "No signing credentials configured. Set CERT_THUMBPRINT or CERT_PFX_PATH + CERT_PASSWORD."
}

$signArgs += $Target

& $signTool @signArgs
if ($LASTEXITCODE -ne 0) {
    throw "signtool sign failed with exit code $LASTEXITCODE"
}

Write-Host "[LEHA Sign] Verifying digital signature..." -ForegroundColor Cyan
& $signTool verify /pa /v $Target
if ($LASTEXITCODE -ne 0) {
    throw "signtool verify failed with exit code $LASTEXITCODE"
}

Write-Host "[LEHA Sign] Signature verified successfully!" -ForegroundColor Green
