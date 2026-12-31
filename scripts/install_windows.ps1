<#
.SYNOPSIS
    Idempotent 1-command Windows installer for Kenforma (conda-forge OCC + OpenBLAS + UI/dev).
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
#>
[CmdletBinding()]
param(
    [string]$EnvName = "kenforma",
    [string]$Extras = "dev,ui"
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

function Find-CondaTool {
    foreach ($cmd in @("mamba", "conda")) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found) { return $found.Source }
    }
    $candidates = @(
        (Join-Path $env:USERPROFILE "miniforge3\condabin\mamba.bat"),
        (Join-Path $env:USERPROFILE "miniforge3\condabin\conda.bat"),
        (Join-Path $env:USERPROFILE "mambaforge\condabin\conda.bat"),
        (Join-Path $env:USERPROFILE "miniconda3\condabin\conda.bat"),
        (Join-Path $env:LOCALAPPDATA "miniforge3\condabin\conda.bat")
    )
    foreach ($path in $candidates) {
        if (Test-Path $path) { return $path }
    }
    return $null
}

$CondaTool = Find-CondaTool
if (-not $CondaTool) {
    Write-Host ""
    Write-Host "ERROR: Neither 'mamba' nor 'conda' was found on PATH." -ForegroundColor Red
    Write-Host "Install Miniforge3 (recommended for pythonocc-core on Windows) with:" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "    winget install -e --id CondaForge.Miniforge3" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Then open a new PowerShell window and re-run:" -ForegroundColor Yellow
    Write-Host "    powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1" -ForegroundColor Cyan
    exit 1
}

Write-Host "[Kenforma] Using $CondaTool" -ForegroundColor Green

$envList = & $CondaTool env list | Out-String
$envExists = $envList -match "(?m)^\s*$([regex]::Escape($EnvName))\s+"

$condaPkgs = @(
    "python=3.12",
    "pythonocc-core=8.0.1.2",
    "numpy",
    "scipy",
    "libblas=*=*openblas"
)

if ($envExists) {
    Write-Host "[Kenforma] Updating existing conda environment '$EnvName'..." -ForegroundColor Green
    & $CondaTool install -y -n $EnvName -c conda-forge --override-channels @condaPkgs
} else {
    Write-Host "[Kenforma] Creating conda environment '$EnvName'..." -ForegroundColor Green
    & $CondaTool create -y -n $EnvName -c conda-forge --override-channels @condaPkgs
}
if ($LASTEXITCODE -ne 0) { throw "Conda environment setup failed (exit $LASTEXITCODE)." }

Write-Host "[Kenforma] Installing Kenforma editable package '.[$Extras]'..." -ForegroundColor Green
Push-Location $RepoRoot
try {
    & $CondaTool run -n $EnvName python -m pip install -e ".[$Extras]"
    if ($LASTEXITCODE -ne 0) { throw "pip install failed (exit $LASTEXITCODE)." }

    Write-Host "[Kenforma] Verifying OpenCASCADE (pythonocc-core)..." -ForegroundColor Green
    & $CondaTool run -n $EnvName python -c "import OCC; print('OCC.VERSION =', OCC.VERSION)"
    if ($LASTEXITCODE -ne 0) { throw "OCC import verification failed." }

    Write-Host "[Kenforma] Running smoke check on examples/first_hour.kenforma..." -ForegroundColor Green
    & $CondaTool run -n $EnvName kenforma check examples/first_hour.kenforma
    if ($LASTEXITCODE -ne 0) { throw "kenforma check failed." }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "[Kenforma] Install complete! Activate with:" -ForegroundColor Green
Write-Host "    conda activate $EnvName" -ForegroundColor Cyan
Write-Host "    kenforma-ui" -ForegroundColor Cyan
