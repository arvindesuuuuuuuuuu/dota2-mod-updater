$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$distDir = Join-Path $projectRoot "dist"
$releaseDir = Join-Path $projectRoot "Release"
$appName = "Dota 2 Mod Updater"
$distAppDir = Join-Path $distDir $appName
$manifestPath = Join-Path $projectRoot "Cargo.toml"

if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
    $cargoBin = Join-Path $env:USERPROFILE ".cargo\bin"
    if (Test-Path -LiteralPath (Join-Path $cargoBin "cargo.exe")) {
        $env:PATH = "$cargoBin;$env:PATH"
    } else {
        throw "Rust toolchain (cargo) was not found. Install Rust from https://rustup.rs/."
    }
}

# Ensure MinGW binutils (dlltool, gcc, windres) are on PATH when using the GNU Rust toolchain.
if (-not (Get-Command dlltool.exe -ErrorAction SilentlyContinue)) {
    $mingwCandidates = @(
        "D:\winlibs-*\mingw64\bin",
        "C:\msys64\mingw64\bin",
        "C:\mingw64\bin",
        (Join-Path $env:LOCALAPPDATA "Programs\winlibs*\mingw64\bin")
    )
    foreach ($pattern in $mingwCandidates) {
        $found = Get-ChildItem -Path $pattern -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found -and (Test-Path -LiteralPath (Join-Path $found.FullName "dlltool.exe"))) {
            $env:PATH = "$($found.FullName);$env:PATH"
            break
        }
    }
}

Write-Host "==> Running Rust tests..."
& cargo test --manifest-path $manifestPath
if ($LASTEXITCODE -ne 0) {
    throw "Rust unit tests failed (exit code $LASTEXITCODE)."
}

Write-Host "==> Building native Rust release binary..."
& cargo build --release --manifest-path $manifestPath
if ($LASTEXITCODE -ne 0) {
    throw "Building release binary failed (exit code $LASTEXITCODE)."
}

$builtExe = Join-Path $projectRoot "target\release\dota2-mod-updater.exe"
if (-not (Test-Path -LiteralPath $builtExe)) {
    throw "Expected compiled executable was not found: $builtExe"
}

New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null
New-Item -ItemType Directory -Force -Path $distAppDir | Out-Null

$releaseExe = Join-Path $releaseDir "$appName.exe"
$distExe = Join-Path $distAppDir "$appName.exe"

Copy-Item -LiteralPath $builtExe -Destination $releaseExe -Force
Copy-Item -LiteralPath $builtExe -Destination $distExe -Force

Write-Host "Built standalone executable: $releaseExe"
Write-Host "Built folder-based app: $distExe"
