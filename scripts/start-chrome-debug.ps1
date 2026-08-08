# Start Chrome with remote debugging for MailSuite automation.
# IMPORTANT: Close ALL Chrome windows first.
# Default: your normal Chrome profile (where MailSuite is installed).
# Isolated empty profile: set CONTACT_CREATOR_CHROME_PROFILE=isolated
$ErrorActionPreference = "Stop"
$Port = 9222

function Read-DotEnvValue([string]$Key) {
    $envFile = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..")).Path ".env"
    if (-not (Test-Path $envFile)) { return $null }
    foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
        $trim = $line.Trim()
        if (-not $trim -or $trim.StartsWith("#")) { continue }
        $parts = $trim.Split("=", 2)
        if ($parts.Length -eq 2 -and $parts[0].Trim() -eq $Key) {
            return $parts[1].Trim().Trim('"').Trim("'")
        }
    }
    return $null
}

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

$defaultProfile = Join-Path $env:LOCALAPPDATA "Google\Chrome\User Data"
$isolatedProfile = Join-Path $env:LOCALAPPDATA "contact-creator-chrome"

$fromEnv = $env:MAILSUITE_CHROME_USER_DATA_DIR
if (-not $fromEnv) { $fromEnv = $env:CONTACT_CREATOR_CHROME_USER_DATA_DIR }
if (-not $fromEnv) { $fromEnv = Read-DotEnvValue "MAILSUITE_CHROME_USER_DATA_DIR" }

$mode = $env:CONTACT_CREATOR_CHROME_PROFILE
if (-not $mode) { $mode = "default" }

if ($fromEnv) {
    $Profile = $fromEnv
    $modeLabel = "custom (.env / env)"
} elseif ($mode -eq "isolated") {
    $Profile = $isolatedProfile
    $modeLabel = "isolated (MailSuite must be installed in THIS profile)"
} else {
    $Profile = $defaultProfile
    $modeLabel = "default Chrome profile (recommended)"
}

New-Item -ItemType Directory -Force -Path $Profile | Out-Null

# Fail fast if Chrome is already running (remote debugging won't attach cleanly).
$running = Get-Process -Name "chrome" -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "ERROR: Chrome is already running." -ForegroundColor Red
    Write-Host "Close ALL Chrome windows/tasks (including tray), then run Chrome디버그.bat again." -ForegroundColor Yellow
    exit 1
}

Write-Host "Chrome debug mode (port $Port)"
Write-Host "Profile mode: $modeLabel"
Write-Host "Profile path: $Profile"
Write-Host ""
Write-Host "Checklist before sending from GUI:" -ForegroundColor Cyan
Write-Host "  1) This Chrome window must have MailSuite extension installed"
Write-Host "  2) Log in to Gmail in this Chrome"
Write-Host "  3) Keep this Chrome open, then click Gmail로 보내기 in the GUI"
Write-Host ""

Start-Process -FilePath $chrome -ArgumentList @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$Profile",
    "https://mail.google.com"
)
