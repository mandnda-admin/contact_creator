# Contact Creator — 개인 PC 최초 설치 (Windows PowerShell)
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
    Write-Host "Python 3.11+ 이 필요합니다. https://www.python.org/downloads/" -ForegroundColor Red
    Write-Host "설치 시 'Add python.exe to PATH' 를 체크하세요."
    exit 1
}

Write-Host "[1/5] 가상환경 (.venv) — Python: $py"
if (-not (Test-Path ".venv")) {
    if ($py -eq "py") {
        & py -3.11 -m venv .venv 2>$null
        if (-not (Test-Path ".venv")) { & py -3 -m venv .venv }
    } else {
        & $py -m venv .venv
    }
}

$pip = Join-Path $Root ".venv\Scripts\pip.exe"
$python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $pip)) {
    Write-Host "가상환경 생성 실패" -ForegroundColor Red
    exit 1
}

Write-Host "[2/5] 패키지 설치"
& $python -m pip install -U pip
& $pip install -e ".[mailsuite]"
try { & $python -m playwright install chrome } catch { Write-Host "playwright chrome 설치는 건너뜁니다." }

Write-Host "[3/5] 폴더 준비"
New-Item -ItemType Directory -Force -Path "data", "credentials", "output" | Out-Null

Write-Host "[4/5] .env"
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "  → .env 를 만들어 두었습니다. API 키를 입력하세요."
} else {
    Write-Host "  → .env 가 이미 있습니다. 덮어쓰지 않았습니다."
}

Write-Host "[5/5] 완료" -ForegroundColor Green
Write-Host ""
Write-Host "다음 단계:"
Write-Host "  1) .env 에 YOUTUBE_API_KEY / GEMINI_API_KEY 입력"
Write-Host "  2) credentials\gmail_client_secret.json 배치"
Write-Host "  3) Gmail인증.bat"
Write-Host "  4) 시작_GUI.bat"
Write-Host ""
Write-Host "자세한 내용: 사용법.md"
