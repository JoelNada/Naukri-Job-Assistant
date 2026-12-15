<#
.SYNOPSIS
    Builds the Naukri Job Assistant Windows executable (.exe) and optional Inno Setup installer.
#>
$ErrorActionPreference = "Stop"

$VenvPython = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    throw "Virtual environment not found at $VenvPython"
}

Write-Host "1. Installing the exact package versions that were tested..." -ForegroundColor Cyan
& $VenvPython -m pip install --quiet --require-hashes -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "Installing the packages failed" }

Write-Host "Building the interface (needs Node.js)..." -ForegroundColor Cyan
npm --prefix ui ci
if ($LASTEXITCODE -ne 0) { throw "Installing the interface's packages failed" }
npm --prefix ui run build
if ($LASTEXITCODE -ne 0) { throw "Building the interface failed" }

Write-Host "2. Building standalone GUI executable with PyInstaller..." -ForegroundColor Cyan
& $VenvPython -m PyInstaller --noconfirm --clean build_exe.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "3. Checking for Inno Setup (ISCC.exe)..." -ForegroundColor Cyan
$iscc = Get-Command iscc -ErrorAction SilentlyContinue
if (-not $iscc) {
    $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}

if ($iscc) {
    Write-Host "Compiling Windows installer (NaukriJobAssistant_Setup.exe)..." -ForegroundColor Green
    & $iscc installer.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Write-Host "Installer created in dist_installer\NaukriJobAssistant_Setup.exe" -ForegroundColor Green
} else {
    Write-Host "Inno Setup (ISCC.exe) not found. Portable app is ready in dist\NaukriJobAssistant\NaukriJobAssistant.exe" -ForegroundColor Yellow
    Write-Host "To build the Setup.exe installer, install Inno Setup 6 (https://jrsoftware.org/isinfo.php) and re-run this script." -ForegroundColor Yellow
}
