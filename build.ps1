$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$venv = Join-Path $projectRoot ".venv"
$python = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -3 -m venv $venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        python -m venv $venv
    } else {
        throw "Python 3.11 or newer was not found."
    }
}

& $python -m pip install --upgrade pip
& $python -m pip install -e ".[build]"
& $python -m unittest discover -s tests -v
& $python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --paths (Join-Path $projectRoot "src") `
    --name "D2Thoughts Mod Updater" `
    (Join-Path $projectRoot "run_updater.py")

Write-Host "Built application: $projectRoot\dist\D2Thoughts Mod Updater"
