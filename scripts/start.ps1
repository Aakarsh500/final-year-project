param(
    [switch]$Reload
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $venvPython)) {
    $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($null -eq $pythonLauncher) {
        throw "Python 3.11+ is required. Install Python, then run this script again."
    }
    & $pythonLauncher.Source -3.11 -m venv (Join-Path $projectRoot ".venv")
}

Push-Location $projectRoot
try {
    & $venvPython -c "import dasf, fastapi, uvicorn" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Installing DASF and development dependencies..."
        & $venvPython -m pip install -e ".[dev]"
    }

    Write-Host "DASF is starting at http://127.0.0.1:8000"
    Write-Host "Press Ctrl+C to stop the server."
    $arguments = @("-m", "dasf.cli", "serve", "--host", "127.0.0.1", "--port", "8000")
    if ($Reload) { $arguments += "--reload" }
    & $venvPython @arguments
}
finally {
    Pop-Location
}
