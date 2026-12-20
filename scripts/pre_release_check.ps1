# Fast local pre-release check before committing, pushing, or tagging a v* release.
# Usage: .\scripts\pre_release_check.ps1

$ErrorActionPreference = "Stop"
$python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }

Write-Host "`n=== 1. Checking VERSION file ===" -ForegroundColor Cyan
if (-not (Test-Path "VERSION")) {
    throw "VERSION file not found."
}
$version = (Get-Content "VERSION" -Raw).Trim()
if ($version -notmatch '^\d{1,5}\.\d{1,5}\.\d{1,5}$') {
    throw "VERSION must look like X.Y.Z, got '$version'."
}
$tag = "v$version"
Write-Host "VERSION = $version (expected tag: $tag)"

Write-Host "`n=== 2. Checking git status ===" -ForegroundColor Cyan
$dirty = git status -s
if ($dirty) {
    Write-Host "Uncommitted changes:" -ForegroundColor Yellow
    $dirty | ForEach-Object { Write-Host "  $_" }
} else {
    Write-Host "Working tree is clean."
}

Write-Host "`n=== 3. Checking UI build ===" -ForegroundColor Cyan
npm --prefix ui run build
if ($LASTEXITCODE -ne 0) { throw "UI build failed." }

Write-Host "`n=== 4. Running compile check ===" -ForegroundColor Cyan
& $python -m compileall -q config.py gui_app.py main.py save_session.py core tests
if ($LASTEXITCODE -ne 0) { throw "compileall failed." }

Write-Host "`n=== 5. Checking ruff / mypy / detect-secrets (if installed) ===" -ForegroundColor Cyan
& $python -c "import ruff" 2>$null
if ($LASTEXITCODE -eq 0) {
    & $python -m ruff check --select E9,F,B006,B023 .
    if ($LASTEXITCODE -ne 0) { throw "ruff check failed." }
} else {
    Write-Host "ruff not installed in current venv (skipped)." -ForegroundColor Yellow
}

& $python -c "import mypy" 2>$null
if ($LASTEXITCODE -eq 0) {
    & $python -m mypy
    if ($LASTEXITCODE -ne 0) { throw "mypy failed." }
} else {
    Write-Host "mypy not installed in current venv (skipped)." -ForegroundColor Yellow
}

if (Get-Command detect-secrets-hook -ErrorAction SilentlyContinue) {
    $files = git ls-files
    detect-secrets-hook --no-verify --baseline .secrets.baseline $files
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 3) { throw "detect-secrets check failed." }
} else {
    Write-Host "detect-secrets-hook not installed (skipped)." -ForegroundColor Yellow
}

Write-Host "`n=== Ready ===" -ForegroundColor Green
Write-Host "To push and trigger the release (only ONCE, no need to wait for main first):"
Write-Host "  git push origin main"
Write-Host "  git tag $tag"
Write-Host "  git push origin $tag"
