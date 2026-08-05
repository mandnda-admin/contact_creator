# ASCII-only PowerShell helpers for Korean Windows (PS 5.1 encoding-safe).
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

function Find-Python {
    $candidates = @("py", "python", "python3")
    foreach ($cmd in $candidates) {
        try {
            $ver = & $cmd -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $ver) {
                $parts = $ver.Trim().Split(".")
                if ([int]$parts[0] -gt 3 -or ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 11)) {
                    return $cmd
                }
            }
        } catch { }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "ERROR: Python 3.11+ required. https://www.python.org/downloads/" -ForegroundColor Red
    Write-Host "During install, check 'Add python.exe to PATH'."
    exit 1
}

if ($py -eq "py") {
    & py -3 "$Root\scripts\setup_personal.py"
} else {
    & $py "$Root\scripts\setup_personal.py"
}
