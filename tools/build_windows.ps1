$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project virtual environment not found. Create it and install the project first; see README.md."
}

$PyInstallerVersion = & $Python -c "import PyInstaller; print(PyInstaller.__version__)" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $Python -m pip install -e ".[build]"
    if ($LASTEXITCODE -ne 0) { throw "Installing the Windows build dependency failed." }
}
& $Python (Join-Path $ProjectRoot "tools\create_icon.py")
if ($LASTEXITCODE -ne 0) { throw "Creating the POSTLY icon failed." }
$env:PYTHONNOUSERSITE = "1"
$env:PYTHONUSERBASE = Join-Path $ProjectRoot ".pyuser"
& $Python -m PyInstaller --noconfirm --clean (Join-Path $ProjectRoot "POSTLY.spec")
$env:PYTHONNOUSERSITE = $null
$env:PYTHONUSERBASE = $null
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed. Review its output above." }

$BuiltExe = Join-Path $ProjectRoot "dist\POSTLY\POSTLY.exe"
if (-not (Test-Path -LiteralPath $BuiltExe -PathType Leaf)) {
    throw "Build finished without the expected dist\POSTLY\POSTLY.exe."
}
Write-Host "Build ready: $BuiltExe"
Write-Host "For a per-user install, run: .\tools\install.ps1"
