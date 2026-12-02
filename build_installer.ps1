param(
    [string]$CompilerPath
)

$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot
$releaseDir = Join-Path $projectRoot "Release"
$setupScript = Join-Path $projectRoot "installer.iss"
$appExecutable = Join-Path $releaseDir "Dota 2 Mod Updater.exe"
$cargoToml = Join-Path $projectRoot "Cargo.toml"

if (-not (Test-Path -LiteralPath $appExecutable)) {
    throw "Build the app executable first using .\build.ps1: $appExecutable"
}

$versionMatch = Select-String -Path $cargoToml -Pattern '^\s*version\s*=\s*"([^"]+)"' | Select-Object -First 1
$appVersion = if ($versionMatch) { $versionMatch.Matches[0].Groups[1].Value } else { "1.2.1" }

if (-not $CompilerPath) {
    $command = Get-Command ISCC.exe, iscc.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) {
        $CompilerPath = $command.Source
    } else {
        $candidates = @(
            (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
            "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            "C:\Program Files\Inno Setup 6\ISCC.exe"
        )
        $CompilerPath = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    }
}

if (-not $CompilerPath -or -not (Test-Path -LiteralPath $CompilerPath)) {
    throw "Inno Setup 6 compiler not found. Install JRSoftware.InnoSetup or pass -CompilerPath."
}

& $CompilerPath "/DAppVersion=$appVersion" $setupScript
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup failed to build the installer (exit code $LASTEXITCODE)."
}

$installer = Join-Path $releaseDir "Dota 2 Mod Updater Setup.exe"
if (-not (Test-Path -LiteralPath $installer)) {
    throw "Inno Setup reported success but the installer was not created: $installer"
}

Write-Host "Built installer (v$appVersion): $installer"
