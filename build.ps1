$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$venv = Join-Path $projectRoot ".venv"
$python = Join-Path $venv "Scripts\python.exe"
$buildDir = Join-Path $projectRoot "build"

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
    --specpath $buildDir `
    --workpath $buildDir `
    --paths (Join-Path $projectRoot "src") `
    --name "Dota 2 Mod Updater" `
    (Join-Path $projectRoot "run_dota2_mod_updater.py")

$resolvedProject = [IO.Path]::GetFullPath($projectRoot)
$resolvedBuild = [IO.Path]::GetFullPath($buildDir)
if (-not $resolvedBuild.StartsWith($resolvedProject + [IO.Path]::DirectorySeparatorChar)) {
    throw "Refusing to clean a build directory outside the project."
}
if (Test-Path -LiteralPath $resolvedBuild) {
    Remove-Item -LiteralPath $resolvedBuild -Recurse -Force
}

Write-Host "Built application: $projectRoot\dist\Dota 2 Mod Updater"
