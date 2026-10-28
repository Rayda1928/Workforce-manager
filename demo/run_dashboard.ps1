# One command for the defence: starts the Workforce Manager service (FastAPI/Uvicorn, port 8000: live operations +
# Lab API) and the product dashboard (Streamlit, port 8501). Uses only demo\.venv (the main .venv is not touched).
# Ctrl+C stops the dashboard; the service is stopped with it.
$ErrorActionPreference = "Stop"
$Demo = $PSScriptRoot
$Py = Join-Path $Demo ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { throw "demo\.venv missing - see demo\README.md (Setup)" }
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:DEMO_API_URL = "http://127.0.0.1:8000"

$api = Start-Process -FilePath $Py -ArgumentList "-m", "uvicorn", "product.server:app", "--app-dir", "`"$Demo`"", "--port", "8000" `
    -WorkingDirectory $Demo -PassThru -WindowStyle Minimized
try {
    $ok = $false
    foreach ($i in 1..120) {
        try { Invoke-RestMethod "$env:DEMO_API_URL/health" -TimeoutSec 2 | Out-Null; $ok = $true; break } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ok) { throw "Workforce Manager service did not start" }
    Write-Host "Service ready:   $env:DEMO_API_URL  (API docs: $env:DEMO_API_URL/docs)"
    Write-Host "Dashboard:       http://localhost:8501   (Admin / Lab: http://localhost:8501/lab)"
    Set-Location $Demo  # Streamlit reads the product theme from demo\.streamlit\config.toml
    & $Py -m streamlit run (Join-Path $Demo "dashboard\main.py") --server.headless true --server.port 8501
}
finally {
    if (-not $api.HasExited) { Stop-Process -Id $api.Id }
}
