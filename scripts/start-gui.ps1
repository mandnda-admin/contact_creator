$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root
$streamlit = Join-Path $Root ".venv\Scripts\streamlit.exe"
if (-not (Test-Path $streamlit)) {
    Write-Host "ERROR: Run 설치.bat first." -ForegroundColor Red
    exit 1
}
Write-Host "GUI: http://localhost:8501"
Write-Host "Stop: Ctrl+C"
& $streamlit run app.py --server.port 8501 --server.headless true
