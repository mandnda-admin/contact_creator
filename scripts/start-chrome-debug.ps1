# Start Chrome with remote debugging for MailSuite automation.
# IMPORTANT: Close ALL Chrome windows first.
# Uses the real Chrome profile that already has MailSuite installed.
$ErrorActionPreference = "Stop"
$Port = 9222
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

function Read-DotEnvValue([string]$Key) {
    $envFile = Join-Path $Root ".env"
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

$running = Get-Process -Name "chrome" -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "ERROR: Chrome is already running." -ForegroundColor Red
    Write-Host "Close ALL Chrome windows/tasks (including tray), then run Chrome디버그.bat again." -ForegroundColor Yellow
    exit 1
}

$defaultUserData = Join-Path $env:LOCALAPPDATA "Google\Chrome\User Data"
$userData = $env:MAILSUITE_CHROME_USER_DATA_DIR
if (-not $userData) { $userData = $env:CONTACT_CREATOR_CHROME_USER_DATA_DIR }
if (-not $userData) { $userData = Read-DotEnvValue "MAILSUITE_CHROME_USER_DATA_DIR" }
if (-not $userData) { $userData = $defaultUserData }

$profileDir = $env:CONTACT_CREATOR_CHROME_PROFILE_DIRECTORY
$hasMailSuite = $false

# Detect profile that already has MailSuite extension files.
$py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
try {
    $jsonText = & $py -m contact_creator.chrome_profile "$userData" 2>$null
    if ($jsonText) {
        $info = $jsonText | ConvertFrom-Json
        if ($info.profile_directory) {
            if (-not $profileDir) { $profileDir = [string]$info.profile_directory }
            $hasMailSuite = [bool]$info.has_mailsuite
            if ($info.user_data_dir) { $userData = [string]$info.user_data_dir }
        }
    }
} catch {
    # ignore detection failures; fall back below
}

if (-not $profileDir) { $profileDir = "Default" }

Write-Host "Chrome debug mode (port $Port)"
Write-Host "User data : $userData"
Write-Host "Profile   : $profileDir"
if ($hasMailSuite) {
    Write-Host "MailSuite : detected in this profile" -ForegroundColor Green
} else {
    Write-Host "MailSuite : NOT detected in this profile" -ForegroundColor Yellow
    Write-Host "  -> After Chrome opens, install MailSuite from Chrome Web Store," -ForegroundColor Yellow
    Write-Host "     or set CONTACT_CREATOR_CHROME_PROFILE_DIRECTORY to the profile that has it." -ForegroundColor Yellow
}
Write-Host ""
Write-Host "Do NOT use a blank/automation-only Chrome window." -ForegroundColor Cyan
Write-Host "Keep this Chrome open, confirm MailSuite icon in Gmail, then send from GUI." -ForegroundColor Cyan
Write-Host ""

# Critical: do NOT invent a separate empty user-data-dir.
# Pass the real User Data path + profile-directory so extensions load.
$extUrl = "https://chromewebstore.google.com/detail/email-tracker-by-mailtrac/ndnaehgpjlnokgebbaldlmgkapkpjkkb"
$args = @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$userData",
    "--profile-directory=$profileDir",
    "--disable-features=RendererCodeIntegrity",
    "https://mail.google.com",
    $extUrl
)
Start-Process -FilePath $chrome -ArgumentList $args
