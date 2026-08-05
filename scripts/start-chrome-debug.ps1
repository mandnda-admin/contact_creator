# Start Chrome with remote debugging for MailSuite automation.
# Close all Chrome windows first.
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
    Write-Host "ERROR: Chrome not found." -ForegroundColor Red
    exit 1
}

Write-Host "Chrome debug mode (port $Port)"
Write-Host "Profile: $Profile"
Write-Host "If Chrome is already open, close it and run again."
Start-Process -FilePath $chrome -ArgumentList @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$Profile"
)
