$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root
$streamlit = Join-Path $Root ".venv\Scripts\streamlit.exe"
if (-not (Test-Path $streamlit)) {
    Write-Host "먼저 설치.bat 을 실행하세요." -ForegroundColor Red
    exit 1
}
Write-Host "GUI 시작: http://localhost:8501"
Write-Host "종료: Ctrl+C"
& $streamlit run app.py --server.port 8501 --server.headless true
