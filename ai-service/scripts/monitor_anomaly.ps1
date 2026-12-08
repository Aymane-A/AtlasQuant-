
$ErrorActionPreference = "Stop"

Set-Location "C:\AtlasQuant-"

$python = "C:\AtlasQuant-\ai-service\.venv\Scripts\python.exe"
$validator = ".\ai-service\scripts\anomaly_validation\anomaly_validation.py"

$timestamp = [DateTime]::UtcNow.ToString("yyyyMMddTHHmmssfffZ")

$directory = Join-Path $env:USERPROFILE "AtlasQuant-Monitoring\Model3"

New-Item -ItemType Directory -Path $directory -Force | Out-Null

$reports = Join-Path $directory "reports_$timestamp.zip"
$log = Join-Path $directory "monitoring_$timestamp.txt"

Write-Host "=== AtlasQuant Model 3 Monitoring ===" -ForegroundColor Cyan

git fetch origin anomaly-shadow-log

if ($LASTEXITCODE -ne 0) {
    throw "Git fetch failed"
}

$commit = git rev-parse origin/anomaly-shadow-log

if ($LASTEXITCODE -ne 0) {
    throw "Cannot resolve reports commit"
}

git archive --format=zip --output="$reports" $commit reports

if ($LASTEXITCODE -ne 0) {
    throw "Archive export failed"
}

"UTC: $timestamp" | Set-Content $log
"Reports commit: $commit" | Add-Content $log
"Archive SHA256: $((Get-FileHash $reports).Hash)" | Add-Content $log

& $python $validator status --root . --reports "$reports" |
    Tee-Object -FilePath $log -Append

if ($LASTEXITCODE -ne 0) {
    throw "Validation execution failed"
}

Write-Host ""
Write-Host "Monitoring completed" -ForegroundColor Green
Write-Host "Archive: $reports"
Write-Host "Log: $log"

