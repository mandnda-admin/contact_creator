$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root
$python = Join-Path $Root ".venv\Scripts\python.exe"
$cc = Join-Path $Root ".venv\Scripts\contact-creator.exe"
if (-not (Test-Path $python)) {
    Write-Host "먼저 설치.bat 을 실행하세요." -ForegroundColor Red
    exit 1
}
Write-Host "Gmail OAuth를 시작합니다. 브라우저가 열리면 계정을 허용하세요."
if (Test-Path $cc) {
    & $cc gmail-auth
} else {
    & $python -c "import sys; from contact_creator.cli import app; sys.argv=['contact-creator','gmail-auth']; app()"
}
