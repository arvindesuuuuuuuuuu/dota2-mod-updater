$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$venv = Join-Path $projectRoot ".venv"
$python = Join-Path $venv "Scripts\python.exe"
$buildDir = Join-Path $projectRoot "build"
$distDir = Join-Path $projectRoot "dist"
$releaseDir = Join-Path $projectRoot "Release"
$specDir = Join-Path $buildDir "specs"
$appName = "Dota 2 Mod Updater"

if (-not (Test-Path -LiteralPath $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv $venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m venv $venv
    } else {
        throw "Python 3.11 or newer was not found."
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Creating the build environment failed (exit code $LASTEXITCODE)."
    }
}

if (-not (Test-Path -LiteralPath $python)) {
    throw "The Python virtual environment was not created: $python"
}

& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Upgrading pip failed (exit code $LASTEXITCODE)." }

$projectSpec = $projectRoot + "[build]"
& $python -m pip install -e $projectSpec
if ($LASTEXITCODE -ne 0) { throw "Installing build dependencies failed (exit code $LASTEXITCODE)." }

& $python -m unittest discover -s (Join-Path $projectRoot "tests") -v
if ($LASTEXITCODE -ne 0) { throw "The test suite failed (exit code $LASTEXITCODE)." }

$commonArgs = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    "--specpath", $specDir,
    "--paths", (Join-Path $projectRoot "src"),
    "--name", $appName
)
$entryPoint = Join-Path $projectRoot "run_dota2_mod_updater.py"

$oneDirArgs = $commonArgs + @(
    "--onedir",
    "--distpath", $distDir,
    "--workpath", (Join-Path $buildDir ($appName + "-onedir")),
    $entryPoint
)
& $python @oneDirArgs
if ($LASTEXITCODE -ne 0) { throw "Building the folder-based app failed (exit code $LASTEXITCODE)." }
Write-Host "Built folder-based app: $distDir\$appName\$appName.exe"

$oneFileArgs = $commonArgs + @(
    "--onefile",
    "--distpath", $releaseDir,
    "--workpath", (Join-Path $buildDir ($appName + "-onefile")),
    $entryPoint
)
& $python @oneFileArgs
if ($LASTEXITCODE -ne 0) { throw "Building the standalone executable failed (exit code $LASTEXITCODE)." }
Write-Host "Built standalone executable: $releaseDir\$appName.exe"
