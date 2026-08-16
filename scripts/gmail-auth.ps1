$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root
$python = Join-Path $Root ".venv\Scripts\python.exe"
$cc = Join-Path $Root ".venv\Scripts\contact-creator.exe"
if (-not (Test-Path $python)) {
    Write-Host "ERROR: Run 설치.bat first." -ForegroundColor Red
    exit 1
}
Write-Host "Starting Gmail OAuth. Allow access in the browser."
if (Test-Path $cc) {
    & $cc gmail-auth --browser
} else {
    & $python -c "import sys; from contact_creator.cli import app; sys.argv=['contact-creator','gmail-auth','--browser']; app()"
}
