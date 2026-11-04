# Isolated Human-in-the-Loop DEV validation. Uses ports 8010/8510 so an old
# production dashboard on 8000/8501 cannot mask this run.
$ErrorActionPreference = "Stop"
$Demo = $PSScriptRoot
$Py = Join-Path $Demo ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { throw "demo\.venv missing - see demo\README.md (Setup)" }
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:DEMO_API_URL = "http://127.0.0.1:8010"

$occupied = netstat -ano | Select-String -Pattern ':8010\s', ':8510\s'
if ($occupied) { throw "Ports DEV 8010/8510 already in use. Stop that previous DEV demo before restarting.`n$occupied" }

Write-Host "Preparing the real DEV scenario (about one minute; 16-future what-if calculations)..."
$api = Start-Process -FilePath $Py -ArgumentList "-m", "uvicorn", "product.hil_dev_server:app", "--app-dir", "`"$Demo`"", "--host", "127.0.0.1", "--port", "8010" `
    -WorkingDirectory $Demo -PassThru -WindowStyle Hidden
try {
    $ok = $false
    foreach ($i in 1..360) {
        if ($api.HasExited) { throw "The isolated DEV service stopped during preparation." }
        try { Invoke-RestMethod "$env:DEMO_API_URL/dev-validation/info" -TimeoutSec 2 | Out-Null; $ok = $true; break } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ok) { throw "The isolated DEV service did not become ready." }
    $info = Invoke-RestMethod "$env:DEMO_API_URL/dev-validation/info"
    if ($info.natural_proposal) {
        Write-Host ("Proposal ready: gain {0:N2}; favourable futures {1:P2}; sent at {2} (g_min {3})." -f $info.request.gain, $info.request.share_positive, $info.request.sent, $info.supervisor.g_min)
    } else {
        Write-Host ("No natural proposal on this day with g_min {0} (frozen value: 10). Set DEMO_HIL_DEV_G_MIN to demonstrate the mechanism." -f $info.supervisor.g_min)
    }
    Write-Host "Dashboard DEV: http://localhost:8510"
    Set-Location $Demo
    & $Py -m streamlit run (Join-Path $Demo "dashboard\hil_dev_main.py") --server.headless true --server.port 8510
}
finally {
    if (-not $api.HasExited) { Stop-Process -Id $api.Id }
}
