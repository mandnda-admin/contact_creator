# Chrome 원격 디버깅 (MailSuite 자동화). 기존 Chrome을 모두 종료한 뒤 실행하세요.
$ErrorActionPreference = "Stop"
$Port = 9222
$Profile = Join-Path $env:LOCALAPPDATA "contact-creator-chrome"
New-Item -ItemType Directory -Force -Path $Profile | Out-Null

$chromeCandidates = @(
    "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
)
$chrome = $chromeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) {
    Write-Host "Chrome을 찾을 수 없습니다." -ForegroundColor Red
    exit 1
}

Write-Host "Chrome 디버깅 모드 (port $Port)"
Write-Host "프로필: $Profile"
Write-Host "이미 켜진 Chrome이 있으면 모두 종료한 뒤 다시 실행하세요."
Start-Process -FilePath $chrome -ArgumentList @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$Profile"
)
